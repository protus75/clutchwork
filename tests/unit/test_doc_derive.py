"""Derivation with synthetic specs and scripted model calls."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for document derivation with synthetic specs and scripted model replies: derive classification and fidelity codes, promotion vetoes, section and heading checks, protected-region and verbatim enforcement, diverged-edit refusal, unsafe output path and conduct-file refusal, atomic write order, and the `clutch doc derive` CLI wiring.
# relates: [clutch/__main__.py, clutch/docs_agent/derive.py, clutch/docs_agent/docset.py, clutch/docs_agent/facets.py, clutch/driver.py, clutch/git.py]
# owner: engine
# verified: 98f82808
# hash: 7eaccf9154fed30bf5bc2b5077a52da84ba9afec318beb11351ef98f52208c21

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import __main__ as cli
from clutch.docs_agent import derive as d
from clutch.docs_agent import docset, facets
from clutch.driver import Driver
from clutch.git import GitError
from tests.unit.test_doc_review_runner import driver_for

SOURCE = "# Start\nKeep this\n# End\n~~~\nrequired\n~~~\n"
DRAFT = SOURCE.replace("Keep this", "Retain this")
MANIFEST = "schema: clutch.docset/1.0\ncanonical: {path: plan.md, facets: {audience: developer}}\n"


def draft(text=DRAFT, slug="end"):
    return json.dumps(dict(markdown=text, used_sections=[slug], summary="adapted"))


def audit(verdict="LOSSLESS", *codes):
    findings = [dict(id=str(i), location="End", code=code, message="changed", paved_road="restore") for i, code in enumerate(codes)]
    return json.dumps(dict(summary="audited", verdict=verdict, findings=findings))


@pytest.fixture
def case(tmp_path):
    doc = tmp_path / "doc"

    def write(name, text):
        path = doc / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    for surface, name, inputs in [
        ("doc_derive", "derive", "trigger_instructions facets canonical_sections inputs_manifest retry_findings"),
        ("doc_review", "lens", "role_prompt schema inputs_manifest retry_findings"),
    ]:
        blocks = "\n".join(f"<<clutch-data:begin {k}>>\n{{{{{k}}}}}\n<<clutch-data:end {k}>>" for k in inputs.split())
        write(
            f"{name}.md",
            f'---\nllm_surface: {surface}\ntier: high\neffort: high\nversion: "1.0"\n---\n## Role\nRead\n## Task\nApply\n## Inputs\n{blocks}\n## Output format\nReply\n## On-failure\nRetry',
        )
    header = 'version: "1.0"\nsummary: sample\naliases: []\n'
    write("triggers/derive.md", f"---\ntrigger: derive\n{header}applies_to: [doc_derive]\n---\nAdapt")
    for key in ("type/spec", "type/overview", "audience/developer", "audience/user", "tone/default", "tone/examples"):
        write(f"facets/{key}.md", f"---\nfacet: {key}\n{header}applies_to: [derive]\n---\nApply {key}")
    write(
        "facets/review/compression.md",
        f"""---
facet: review/compression
{header}applies_to: [review]
verdicts: [LOSSY, LOSSY-MINOR, LOSSLESS]
stages: [{{role: fidelity, count: 1, isolated: true, sees: [document]}}]
---
## Role: fidelity
Compare <PLAN_PATH> with <SPEC_PATH>
## Schema: fidelity
Describe losses""",
    )
    (tmp_path / "docset.yaml").write_text(MANIFEST)
    (tmp_path / "plan.md").write_text(SOURCE)

    def run(*script, kind="spec", audience="user", **kwargs):
        run.driver = driver_for(tmp_path, script)
        return asyncio.run(d.derive_document(run.driver, tmp_path, kind, audience, specs_dir=tmp_path, doc_specs_dir=doc, clock=lambda: datetime(2024, 5, 6, tzinfo=UTC), **kwargs))

    return run


def test_classify_derive_and_fidelity_codes():
    # Audience alone would downgrade a spec, type alone would downgrade a same-audience overview.
    classes = [d.classify_derive({"audience": "developer"}, dict(type=t, audience=a)) for t, a in [("spec", "user"), ("overview", "developer"), ("overview", "user")]]
    assert classes == ["form_only", "form_only", "audience_change"]
    # A shared set permits DROPPED for a new audience or loses form checks.
    assert [d.fidelity_codes_for(c) for c in classes[1:]] == [
        {"DROPPED", "ALTERED", "INVENTED", "RESOLVED AMBIGUITY", "VERBATIM VIOLATION", "BROKEN REFERENCE"},
        {"ALTERED", "INVENTED", "RESOLVED AMBIGUITY"},
    ]


def test_can_promote_spec_requires_all_four_conditions(case):
    result = case(draft(), audit())
    # Trusting promotion_ready alone bypasses each of these independent vetoes.
    updates = [{}, dict(facets={"type": "overview"}), dict(fidelity_verdict="LOSSY"), dict(mechanical_findings=d.check_protected_regions(SOURCE, ""))]
    assert [d.can_promote_spec(result.model_copy(update=u), human_reviewed_diff=True) for u in updates] + [d.can_promote_spec(result, human_reviewed_diff=False)] == [True, False, False, False, False]


def test_check_derived_reply_rejects_unknown_sections_and_bad_headings():
    def errors(text, kind="spec", slug="end"):
        reply = d.DeriveReply.model_validate_json(draft(text, slug))
        return [f.code for f in d.check_derived_reply(reply, canonical_text=SOURCE, canonical_sections=docset.hash_markdown_sections(SOURCE), type_tag=kind)]

    # Set comparison misses reordering, raw line matching counts fenced headings, exact equality rejects extra headings.
    assert [errors(DRAFT, slug="absent"), errors("# End"), errors("# End\n# Start"), errors("~~~\n# Start\n~~~", "overview"), errors("# Intro\n" + DRAFT), errors("# Intro", "overview")] == [
        ["doc_used_sections"],
        ["doc_sections"],
        ["doc_sections"],
        ["doc_sections"],
        [],
        [],
    ]


def test_form_only_derive_records_fidelity_and_preserves_renders(case, tmp_path):
    path = tmp_path / "docset.yaml"
    case(draft(), audit())
    manifest = docset.load_docset(path)
    render = docset.DerivedRender(format="html", path="spec.html")
    manifest.derived[0].renders.append(render)
    docset.write_docset(path, manifest)
    example = tmp_path / "sample.md"
    example.write_text("style")
    result = case(draft(slug="wrong"), draft("# End"), draft(), audit(), commit="abc", example_paths=[example], tone_tag="examples")
    _, retry, corrected, review = case.driver.llm.requests
    # A retry without feedback or a shared file list leaks examples into the audit.
    assert ("doc_used_sections" in retry.rendered, "doc_sections" in corrected.rendered, [i.rel_path for i in corrected.isolated_inputs], [i.rel_path for i in review.isolated_inputs]) == (
        True,
        True,
        ["plan.md", "examples/sample.md"],
        ["plan.md", "spec.md", "protected-regions-diff.json"],
    )
    saved = docset.load_docset(path)
    [doc] = saved.derived
    live = docset.hash_markdown_sections(SOURCE)
    # Replacing the row wholesale loses renders, hashing all headings records unused Start.
    assert (saved.canonical.sections, doc.renders, doc.built_from.model_dump(), doc.hash, doc.fidelity.model_dump(), result.promotion_ready, docset.docset_status(path)["derived"][0]["state"]) == (
        live,
        [render],
        dict(commit="abc", sections={"end": live["end"]}),
        docset.hash_bytes(DRAFT.encode()),
        dict(verdict="LOSSLESS", report="reviews/2024-05-06-fidelity-spec.md"),
        True,
        "current",
    )


def test_form_only_mechanical_violation_requires_non_lossless_and_verbatim_finding(case):
    code = "VERBATIM VIOLATION"
    result = case(draft(DRAFT.replace("required", "changed")), audit("LOSSLESS", code), audit("LOSSY", "ALTERED"), audit("LOSSY-MINOR", code))
    requests = case.driver.llm.requests
    # Checking only one half of the contract accepts the first or second reply.
    assert (
        json.loads(requests[1].isolated_inputs[-1].content)[0]["line"],
        ["verbatim_violation" in r.rendered for r in requests[2:]],
        result.fidelity_verdict,
        result.mechanical_findings[0].code,
    ) == (4, [True, True], "LOSSY-MINOR", "verbatim_violation")


def test_audience_change_derive_rejects_dropped_and_accepts_allowed_codes(case):
    codes = ["INVENTED", "ALTERED", "RESOLVED AMBIGUITY"]
    result = case(draft("# Intro"), audit("LOSSY", "DROPPED"), audit("LOSSY", *codes), kind="overview")
    first, last = case.driver.llm.requests[1], case.driver.llm.requests[-1]
    # Full compression rules would report the missing fence or accept the first reply.
    assert (
        [i.rel_path for i in first.isolated_inputs],
        "Intentional omissions" in first.rendered,
        "doc_fidelity_class" in last.rendered,
        [f.code for f in result.fidelity_findings],
        result.derived_path,
    ) == (["plan.md", "overview.user.md"], True, True, codes, "overview.user.md")


@pytest.mark.parametrize("stale", [True, False])
def test_diverged_refusal_and_discard_edits(case, tmp_path, stale):
    case(draft(), audit())
    target = tmp_path / "spec.md"
    target.write_text("local")
    if stale:
        (tmp_path / "plan.md").write_text(SOURCE + "new")
    # Checking only one state or checking after generation would consume the script.
    with pytest.raises(d.DocDeriveError, match="discard-edits"):
        case(draft(), audit())
    assert (case.driver.llm.requests, target.read_text()) == ([], "local")
    case(draft(), audit(), discard_edits=True)
    # A silent skip ignores the explicit override.
    assert target.read_text() == DRAFT


@pytest.mark.parametrize("name", ["ClAuDe.md", "AGENTS.md", "ReViews/history.md", "missing.md"])
def test_conduct_files_and_reviews_never_staged(case, tmp_path, name):
    path = tmp_path / name
    if name != "missing.md":
        path.parent.mkdir(exist_ok=True)
        path.write_text("private")
    # Testing only the staged basename loses the original reviews segment.
    with pytest.raises(d.DocDeriveError, match="Omit|missing.md"):
        case(draft(), audit(), example_paths=[path])
    assert not case.driver.llm.requests


@pytest.mark.parametrize("name", ["/outside", "C:/bad", "../escape", "bad\\name", "bad\0name", "plan.md", "docset.yaml", "nested/REVIEWS/report.md", "agents.md", "./plan.md"])
def test_out_path_safety_and_reviews_refusal(case, name):
    # Deferring validation to the fidelity call exposes an unsafe name to the driver.
    with pytest.raises(d.DocDeriveError, match="Choose|Omit|--out"):
        case(draft(), audit(), out_path=name)
    assert not case.driver.llm.requests


def test_derive_writes_file_report_and_manifest_atomically(case, tmp_path, monkeypatch):
    writes = []

    def record(path, text):
        writes.append(path.relative_to(tmp_path).as_posix())
        atomic(path, text)

    atomic = d.atomic_write
    monkeypatch.setattr(d, "atomic_write", record)
    monkeypatch.setattr(docset, "atomic_write", record)
    with pytest.raises(d.DocDeriveError, match="gate_failed"):
        case(draft(), *[audit("UNKNOWN")] * 3)
    result = case(draft(), audit(), out_path="sub/My Spec.md")
    # Direct writes, publishing failed drafts, or updating provenance first change this trace.
    assert (writes, (tmp_path / result.derived_path).read_bytes(), "Verdict: LOSSLESS" in (tmp_path / result.fidelity_report).read_text()) == (
        ["reviews/2024-05-06-fidelity-my-spec.md", "sub/My Spec.md", "docset.yaml"],
        DRAFT.encode(),
        True,
    )


def test_cli_doc_derive_and_config_free_siblings(case, tmp_path, monkeypatch, capsys):
    def run(*args):
        rc = cli.main(["doc", *args], cwd=tmp_path, env={})
        streams = capsys.readouterr()
        return rc, streams.out, streams.err

    monkeypatch.setattr(facets, "DEFAULT_DOC_SPECS_DIR", tmp_path / "doc")
    # Moving the whole group behind config would refuse all three.
    for args, marker in [(("facets", "--trigger", "derive", "--dimension", "tone"), "tone/examples"), (("render", "plan.md", "--format", "markdown"), "Keep this"), (("status", "."), "plan.md")]:
        rc, out, _ = run(*args)
        assert (rc, marker in out) == (0, True)
    close = AsyncMock()
    monkeypatch.setattr(cli, "load_config", lambda *a, **k: SimpleNamespace(state_dir=tmp_path))
    monkeypatch.setattr(cli, "build_control", lambda checkout: SimpleNamespace(providers=SimpleNamespace(close=close)))
    monkeypatch.setattr(cli, "_preflighted_llm", AsyncMock())
    monkeypatch.setattr(cli.Git, "rev_parse", AsyncMock(side_effect=["head", GitError([], 1, "", "missing"), "head"]))
    monkeypatch.setattr(Driver, "from_config", lambda *a, **k: case.driver)
    result = case(draft(), audit(), out_path="custom.md")
    derive = AsyncMock(side_effect=[result, result, d.DocDeriveError("Use --discard-edits")])
    monkeypatch.setattr(d, "derive_document", derive)
    args = "derive . --type spec --audience user --tone examples --out custom.md --examples a b --discard-edits".split()
    # Dropping options or resolving examples against the process directory gives different arguments.
    assert run(*args) == (0, "doc derive: custom.md (LOSSLESS)\n", "")
    call = derive.await_args
    assert (call.args, {k: v for k, v in call.kwargs.items() if k != "clock"}) == (
        (case.driver, tmp_path, "spec", "user"),
        dict(tone_tag="examples", out_path="custom.md", example_paths=[tmp_path / "a", tmp_path / "b"], discard_edits=True, commit="head"),
    )
    rc, out, _ = run(*args, "--json")
    # Missing HEAD must still yield structured success.
    assert (rc, json.loads(out), derive.await_args.kwargs["commit"]) == (0, result.model_dump(), None)
    # A success-only cleanup leaks the refused invocation's session.
    assert (run(*args), close.await_count) == ((2, "", "clutch doc derive: Use --discard-edits\n"), 3)
