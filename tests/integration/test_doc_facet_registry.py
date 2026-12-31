"""Check the installed document vocabulary against the shipped instructions."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the shipped doc trigger and facet spec files under clutch/specs/doc match the registry, resolve selections, enforce theme format requirements, and appear in the full `clutch doc facets --json` listing.
# relates: [clutch/__main__.py, clutch/docs_agent/facets.py]
# owner: engine
# verified: 08c7ea4c
# hash: 7b9f035c8e4e1f8dd133b21564988116f7d9020de11ee2cc5a702c2a30b7074f

import json
from pathlib import Path

import pytest

from clutch.__main__ import main
from clutch.docs_agent import facets as f

ROOT = Path(__file__).resolve().parents[2] / "clutch/specs/doc"


@pytest.mark.parametrize("directory,registry,loader", [("triggers", f.TRIGGER_FILES, f.load_trigger), ("facets", f.FACETS, f.load_facet)])
def test_shipped_files(directory, registry, loader):
    files = {str(p.relative_to(ROOT)) for p in (ROOT / directory).rglob("*") if p.is_file()}
    # Detect both orphan files and multiple keys pointing to one file.
    assert sorted(files) == sorted(registry.values())
    for key, path in registry.items():
        assert "<!-- clutch:meta" not in (ROOT / path).read_text()
        doc = loader(key)
        assert (doc.key, doc.version) == (key, "1.0")
        if directory == "triggers":
            assert (tuple(doc.dimensions), tuple(doc.applies_to), doc.aliases) == (f.TRIGGER_DIMENSIONS[key], f.TRIGGER_SURFACES[key], [a for a, k in f.TRIGGER_ALIASES.items() if k == key])


@pytest.mark.parametrize(
    "trigger,selection,keys",
    [
        ("create", {"type": "plan", "audience": "developer", "tone": "default"}, ["type/plan", "audience/developer", "tone/default"]),
        ("render", {"format": "html", "theme": "light"}, ["format/html", "theme/light"]),
    ],
)
def test_selection(trigger, selection, keys):
    active, docs = f.resolve_selection(trigger, selection)
    assert (active.key, [doc.key for doc in docs]) == (trigger, keys)


def test_markdown_has_no_theme():
    with pytest.raises(f.FacetError, match="theme/light requires format.*html.*pdf"):
        f.resolve_selection("render", {"format": "markdown", "theme": "light"})


def test_complete_listing(tmp_path, capsys):
    assert main(["doc", "facets", "--json"], cwd=tmp_path) == 0
    listing = json.loads(capsys.readouterr().out)
    assert list(listing["triggers"]) == ["create", "derive", "review", "revise", "render"]
    assert {dim: len(tags) for dim, tags in listing["facets"].items()} == {"type": 11, "audience": 6, "tone": 2, "review": 8, "format": 3, "theme": 2}
