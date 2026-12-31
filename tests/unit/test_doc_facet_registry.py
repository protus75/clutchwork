"""Exercise the registry with synthetic instructions only."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the doc facet registry against synthetic specs: trigger and facet frontmatter parsing and validation, review lens aliases, lookup errors, lazy loading, dimension, requires and applicability refusals, and the `doc facets` CLI output.
# relates: [clutch/__main__.py, clutch/docs_agent/facets.py]
# owner: engine
# verified: 1ebfe501
# hash: fbd6caffad865b3261016778f425f0a46332a2c199289c0d431c338e523f2f89

import json
from pathlib import Path

import pytest
import yaml

from clutch.__main__ import main
from clutch.docs_agent import facets as f

CREATE = dict(trigger="create", aliases=["draft"], applies_to=["doc_draft"])
PLAN = dict(facet="type/plan", applies_to=["create"])
STAGE = dict(role="panel", count=3, isolated=True, sees=["document"])
LENS = dict(facet="review/scope", applies_to=["review"], source="prompt.md", params={"PHASE": "required"}, stages=[STAGE], verdicts=["CUT", "KEEP"])


def spec(**fields):
    data = {"version": "2.1", "summary": "Synthetic guide", **fields}
    return "---\n" + yaml.safe_dump(data) + "---\nGuide body"


@pytest.fixture
def specs(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "DEFAULT_DOC_SPECS_DIR", tmp_path)
    for key, path in f.TRIGGER_FILES.items():
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(spec(trigger=key, aliases=[a for a, k in f.TRIGGER_ALIASES.items() if k == key], applies_to=list(f.TRIGGER_SURFACES[key]), summary="Run " + key))
    for key, path in f.FACETS.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        dim = key.split("/")[0]
        applies = [k for k, dims in f.TRIGGER_DIMENSIONS.items() if dim in dims]
        requires = [{"format": ["html", "pdf"]}] if dim == "theme" else []
        file.write_text(spec(facet=key, applies_to=applies, requires=requires, summary="Use " + key))
    return tmp_path


def test_trigger_aliases_and_defaults(specs):
    # Catch a literal alias lookup or dropped default dimensions.
    t = f.parse_trigger("draft", spec(**CREATE))
    assert (t.key, t.dimensions, t.aliases, t.applies_to, t.version, t.summary, t.body) == ("create", ["type", "audience", "tone"], ["draft"], ["doc_draft"], "2.1", "Synthetic guide", "Guide body")
    assert f.load_trigger("fold").summary == "Run revise"


@pytest.mark.parametrize(
    "text,reason",
    [
        ("no header", "delimiters"),
        ("---\n[\n---\nx", "YAML"),
        ("---\n[]\n---\nx", "keys"),
        (spec(**CREATE).removesuffix("Guide body"), "body"),
        *[
            (spec(**(CREATE | change)), reason)
            for change, reason in [
                ({"trigger": "draft"}, "set trigger"),
                ({"dimensions": ["bogus"]}, "dimensions"),
                ({"version": 1}, "version"),
                ({"summary": " "}, "summary"),
                ({"aliases": "draft"}, "aliases"),
                ({"applies_to": [3]}, "applies_to"),
                ({"extra": 1}, "keys"),
            ]
        ],
    ],
)
def test_invalid_trigger(text, reason):
    with pytest.raises(f.FacetError, match="triggers/create.md frontmatter.*" + reason):
        f.parse_trigger("create", text)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"facet": "type/api"}, "set facet"),
        ({"applies_to": []}, "applies_to"),
        ({"applies_to": ["draft"]}, "applies_to"),
        ({"requires": {"tone": ["default"]}}, "requires"),
        ({"requires": [{"bad": ["x"]}]}, "requires"),
        ({"requires": [{"tone": [""]}]}, "requires"),
        *[({field: value}, "keys") for field, value in LENS.items() if field not in PLAN],
    ],
)
def test_invalid_facet(change, reason):
    with pytest.raises(f.FacetError, match="frontmatter.*" + reason):
        f.parse_facet("type/plan", spec(**(PLAN | change)))


def test_lens_extension_and_alias(tmp_path):
    (tmp_path / "lens.md").write_text(spec(**LENS, aliases=["cut"]))
    lens = f.load_facet("review/cut", specs_dir=tmp_path, extra_facets={"review/cut": "review/scope", "review/scope": "lens.md"})
    # An alias must preserve the complete canonical lens.
    assert (lens.key, lens.dimension, lens.tag, lens.aliases, lens.source, lens.params, lens.stages, lens.verdicts) == (
        "review/scope",
        "review",
        "scope",
        ["cut"],
        "prompt.md",
        {"PHASE": "required"},
        [STAGE],
        ["CUT", "KEEP"],
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("source", " "),
        ("params", {1: "x"}),
        ("params", {"x": 1}),
        ("verdicts", None),
        ("verdicts", [""]),
        ("stages", None),
        ("stages", []),
        *[("stages", [STAGE | change]) for change in ({"role": ""}, {"count": 0}, {"count": True}, {"isolated": 1}, {"sees": "all"})],
    ],
)
def test_invalid_lens(field, value):
    data = LENS.copy()
    if value is None:
        del data[field]
    else:
        data[field] = value
    with pytest.raises(f.FacetError, match="frontmatter.*" + field):
        f.parse_facet("review/scope", spec(**data))


def test_lookup_errors(tmp_path):
    with pytest.raises(f.FacetError, match="type/plan.*type/roadmap"):
        f.load_facet("type/missing", specs_dir=tmp_path)
    with pytest.raises(f.FacetError, match="facets/type/plan.md frontmatter"):
        f.load_facet("type/plan", specs_dir=tmp_path)
    with pytest.raises(f.FacetError, match="under"):
        f.load_facet("type/other", specs_dir=tmp_path, extra_facets={"type/other": "../outside"})
    with pytest.raises(f.FacetError, match="dimension/tag"):
        f.parse_facet("unknown/plan", spec(**PLAN))


def test_only_selected_files(specs, monkeypatch):
    opened = []
    original = Path.open

    def track(path, *args, **kwargs):
        opened.append(str(path.relative_to(specs)))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    trigger, loaded = f.resolve_selection("render", {"theme": "light", "format": "html"})
    # Detect eager reads, duplicate opens and dropped or reordered selections.
    assert opened == ["triggers/render.md", "facets/theme/light.md", "facets/format/html.md"]
    assert (trigger.key, [doc.key for doc in loaded]) == ("render", ["theme/light", "format/html"])


@pytest.mark.parametrize("dimension", ["type", "bogus"])
def test_dimension_refusal(specs, dimension):
    with pytest.raises(f.FacetError, match="render.*format.*theme"):
        f.resolve_selection("render", {dimension: "plan"})


def test_requires(specs):
    with pytest.raises(f.FacetError, match="theme/light requires format.*html.*pdf"):
        f.resolve_selection("render", {"format": "markdown", "theme": "light"}, specs_dir=specs)


def test_applicability(specs):
    (specs / f.FACETS["type/plan"]).write_text(spec(**PLAN))
    with pytest.raises(f.FacetError, match="type/plan.*create"):
        f.resolve_selection("derive", {"type": "plan"})
    # Dimension alone would include the create-only plan.
    expected = {tag: "Use type/" + tag for tag in f.FACET_TAGS["type"] if tag != "plan"}
    assert f.list_facets(trigger="derive", dimension="type") == {"triggers": {"derive": "Run derive"}, "facets": {"type": expected}}


def test_cli(specs, capsys):
    assert main(["doc", "facets", "--trigger", "draft", "--dimension", "tone", "--json"], cwd=specs) == 0
    assert json.loads(capsys.readouterr().out) == {"triggers": {"create": "Run create"}, "facets": {"tone": {"default": "Use tone/default", "examples": "Use tone/examples"}}}
    assert main(["doc", "facets", "--trigger", "render", "--dimension", "theme"], cwd=specs) == 0
    assert capsys.readouterr().out.splitlines() == ["Triggers", "  render: Run render", "theme", "  theme/dark: Use theme/dark", "  theme/light: Use theme/light"]


@pytest.mark.parametrize("flag,choices", [("--dimension", "type.*theme"), ("--trigger", "revise.*fold")])
def test_cli_refusal(specs, capsys, flag, choices):
    import re

    assert main(["doc", "facets", flag, "unknown"], cwd=specs) == 2
    assert re.search(choices, capsys.readouterr().err)
