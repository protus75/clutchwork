# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the doc review runner: Finding scope validation, panel findings union, location/verdict/accounting checks, isolated panel and synthesis retries, report markdown, and rejection of invalid inputs or lens definitions.
# relates: [clutch/artifacts.py, clutch/docs_agent/review.py, clutch/driver.py, clutch/llm.py, clutch/panel.py, clutch/providers.py, clutch/redact.py]
# owner: engine
# verified: 1c4f95ac
# hash: 1c89f7d43bc31f53eb9dd88bf086c4757ea8ffd9ca1b093c3204a88fd9af943e
import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from clutch.artifacts import Finding
from clutch.docs_agent.review import DocFinding, DocReviewError, PanelistReply, SynthesisReply, check_accounting, check_locations, check_verdict, render_report_markdown, run_doc_review
from clutch.driver import Driver, Spool
from clutch.llm import FakeLLM, IsolatedInput, LLMResult
from clutch.panel import PanelMember, findings_union
from clutch.providers import ProviderCallError, spec_version
from clutch.redact import Redactor
from tests.fakes import FakeClock, FakeFileSystem, FakeJournal

BASE = dict(code="contrast", message="too dim", paved_road="darken")
DOC = "# New Goals!\ntext\n```\n# Fiction\n```\nOverview\n==="


@pytest.mark.parametrize("fields", [dict(root_path="css"), dict(scope="page", affected_count=2), dict(affected_count=1), dict(scope="systemic", affected_count=0)])
def test_reject_unscoped_roots_and_invalid_counts(fields):
    with pytest.raises(ValidationError):
        Finding(**BASE, **fields)


@pytest.mark.parametrize("context", [{}, {"scope": "page", "root_path": "layout"}, {"scope": "systemic", "root_path": "css", "affected_count": 4}])
def test_finding_json_preserves_legacy_nulls_and_only_supplied_context(context):
    # Global exclude_none loses legacy keys, unconditional exclusion loses root evidence.
    finding = Finding(**BASE, **context)
    assert finding.model_dump(mode="json") == dict(**BASE, path=None, line=None, kind=None, unit=None, **context)


def test_optional_context_and_distinct_lines():
    plain = Finding(**BASE)
    page = Finding(**BASE, scope="page")
    # Unscoped findings must not acquire implicit page scope.
    assert (plain.scope, page.scope) == (None, "page")
    replies = [PanelistReply(summary="x", verdict="approve", findings=[DocFinding(**BASE, location="L1", path="p", line=i, id=str(i)) for i in (1, 2)])]
    merged, facts = findings_union(replies, [PanelMember(provider="a", model="b", verdict="approve")])
    assert ([f.line for f in merged.findings], facts.verdict_counts) == ([1, 2], {"approve": 1})


@pytest.mark.parametrize("reported", [None, 7])
def test_root_union_preserves_pages_votes_and_reported_extent(reported):
    def reply(i, vote):
        finding = DocFinding(**BASE, id="x", location="L1", scope="page", path=f"p{i}", line=i, root_path="css")
        return PanelistReply(summary="fix", verdict=vote, findings=[finding])

    replies = [reply(1, "pass"), reply(2, "stop"), reply(1, None)]
    if reported:
        replies[-1].findings.append(DocFinding(**BASE, id="y", location="L2", scope="systemic", root_path="css", path="css", affected_count=reported))
    members = [PanelMember(provider="p", model="q", verdict=r.verdict) for r in replies]
    result, facts = findings_union(replies, members, verdict_order=["stop", "pass"])
    [item] = facts.merged
    [finding] = result.findings
    # A first-vote winner or a last-page overwrite loses evidence.
    assert (result.verdict, facts.verdict_counts, item.members, item.affected_paths) == ("stop", {"pass": 1, "stop": 1}, [0, 1, 2], ["p1", "p2"])
    assert (finding.scope, finding.path, finding.root_path, finding.line, finding.affected_count, finding.message.splitlines()[:2]) == (
        "systemic",
        "css",
        "css",
        None,
        reported or 2,
        ["p1: too dim", "p2: too dim"],
    )
    with pytest.raises(ValueError):
        findings_union(replies, members, verdict_order=["pass"])


def test_location_and_verdict_boundaries():
    locations = ["Overview", "new goals!", "#NEW-GOALS", "L1-L5", "line 2", "Fiction", "missing", "0", "L2-8", "3-1"]
    errors = check_locations([DocFinding(**BASE, id="a", location=loc) for loc in locations], DOC)
    assert [(e.code, e.message) for e in errors] == [("doc_location", f"Unknown location {loc}") for loc in locations[5:]]
    assert [[e.code for e in check_verdict(v, ["pass"], required=req)] for v, req in [(None, False), (None, True), ("bad", False), ("pass", True)]] == [[], ["doc_verdict"], ["doc_verdict"], []]


def cluster(msg, *ids, blocking=False):
    return {**BASE, "location": "New Goals!", "message": msg, "finding_ids": list(ids), "blocking": blocking}


FINAL = dict(
    summary="fix gaps",
    verdict="stop",
    clusters=[cluster("minor", "m0:a"), cluster("common", "m0:b", "m1:b"), dict(cluster("urgent", "m1:a", blocking=True), scope="systemic", root_path="layout.css", affected_count=6)],
    findability=[cluster("buried", "m0:c")],
    low_confidence=[cluster("weak", "m1:c")],
    dropped=[dict(finding_id="m0:d", reason="opinion")],
    disagreements=["cost"],
)


@pytest.mark.parametrize("extra", [[], ["m1:c"], ["ghost"]])
def test_accounting_all_buckets(extra):
    reply = SynthesisReply(**FINAL)
    expected = ["m0:a", "m0:b", "m1:b", "m1:a", "m0:c", "m1:c", "m0:d"]
    assert check_accounting(reply, expected) == []
    reply.clusters[0].finding_ids.extend(extra)
    assert [e.code for e in check_accounting(reply, expected if extra else [*expected, "lost"])] == ["doc_accounting"]


@pytest.fixture
def specs(tmp_path):
    doc = tmp_path / "doc"
    (doc / "triggers").mkdir(parents=True)
    (doc / "triggers/review.md").write_text('---\ntrigger: review\nsummary: test\nversion: "1"\naliases: []\napplies_to: [doc_review]\n---\nReview')
    blocks = "\n".join(f"<<clutch-data:begin {key}>>\n{{{{{key}}}}}\n<<clutch-data:end {key}>>" for key in ("role_prompt", "schema", "inputs_manifest", "retry_findings"))
    (doc / "lens.md").write_text(
        """---
llm_surface: doc_review
tier: high
effort: high
version: "2.1"
---
## Role
Review
## Task
Read
## Inputs
"""
        + blocks
        + """
## Output format
The first character of your reply is `{` and the last is `}`; no prose, markdown or code fence surrounds the object.
## On-failure
Retry
"""
    )
    (doc / "demo.md").write_text("""---
facet: review/demo
version: "1"
summary: demo
applies_to: [review]
params: {FILE: document, PHASE: required}
verdicts: [stop, pass]
stages:
  - {role: inspect, count: 3, isolated: true, sees: [document]}
  - {role: combine, count: 1, isolated: true, sees: [document, stage.0]}
---
## Role: inspect
Read <FILE> for <PHASE>
## Schema: inspect
Check feasibility
## Role: combine
Reconcile
""")
    return dict(lens="demo", document_name="plan.md", document_text=DOC, params={"PHASE": "release"}, panel_count=2, extra_facets={"review/demo": "demo.md"}, specs_dir=tmp_path, doc_specs_dir=doc)


def driver_for(root, script):
    async def sleep(_):
        await asyncio.Event().wait()

    clock, redactor = FakeClock(), Redactor({})
    return Driver(
        llm=FakeLLM(script),
        journal=FakeJournal(clock),
        redactor=redactor,
        spool=Spool(root, redactor, FakeFileSystem()),
        log=SimpleNamespace(event=lambda *a, **kw: None),
        clock=clock,
        sleep=sleep,
        severity={},
        retry_cap=2,
    )


def sample(model, keys, **fields):
    data = dict(summary="read", findings=[dict(**BASE, id=k, location="L2") for k in keys], **fields)
    return LLMResult(json.dumps(data), None, None, "local", model, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [None, "maybe"])
async def test_verdictless_members_and_repaired_synthesis(specs, bad):
    root = specs["specs_dir"]
    assert spec_version("doc_review", specs_dir=root) == "2.1"
    driver = driver_for(root, [sample("first", "abcd"), sample("second", "abc"), json.dumps(dict(FINAL, verdict=bad)), json.dumps(dict(FINAL, dropped=[])), json.dumps(FINAL)])
    image = IsolatedInput("preview.png", b"png")
    report = await run_doc_review(driver, **specs, render_artifacts=[IsolatedInput(image.rel_path, image.content, "render_artifact", image.digest)])
    requests = driver.llm.requests
    files = ["plan.md", "preview.png"]
    assert [(r.surface, r.isolated, [i.rel_path for i in r.isolated_inputs]) for r in requests] == [("doc_review", True, files)] * 2 + [
        ("doc_review", True, files + ["stage-0/member-0.json", "stage-0/member-1.json", "stage-0/panel-union.json"])
    ] * 3
    assert all(text in requests[0].rendered for text in ("Read plan.md for release", "Check feasibility"))
    assert ("doc_verdict" in requests[3].rendered, "doc_accounting" in requests[4].rendered, report.verdict) == (True, True, "stop")
    panel = report.stages[0].panel
    assert ([(m.provider, m.model, m.verdict) for m in panel.members], panel.agreement_kind, panel.verdict_counts, report.stages[0].verdict) == (
        [("local", "first", None), ("local", "second", None)],
        "models",
        {},
        None,
    )
    a, b, union = [json.loads(i.content) for i in requests[2].isolated_inputs[2:]]
    assert (a["verdict"], b["verdict"], a["findings"][0]["id"], b["findings"][0]["id"], union) == (None, None, "m0:a", "m1:a", panel.model_dump())
    assert [c.message for c in report.clusters] == ["urgent", "common", "minor"]
    markdown = render_report_markdown(report)
    for piece in (
        "demo review of plan.md",
        "Verdict: stop",
        "fix gaps",
        "| local | second | - |",
        "Agreement: models",
        "[2] New Goals! — common",
        "**Blocking** New Goals! (root: layout.css) (affected: 6)",
        "buried",
        "weak",
        "m0:d — opinion",
        "cost",
    ):
        assert piece in markdown


@pytest.mark.asyncio
async def test_direct_panel_and_drops(specs):
    path = specs["doc_specs_dir"] / "demo.md"
    path.write_text("\n".join(s for s in path.read_text().splitlines() if "role: combine" not in s))
    failure = ProviderCallError("fake", "failed", rc=1, stderr_tail="bad")
    driver = driver_for(path.parent, [failure, sample("a", "x"), sample("a", "x", verdict="pass"), sample("b", "y", verdict="stop")])
    report = await run_doc_review(driver, **(specs | {"panel_count": 3}))
    assert (report.verdict, report.stages[0].panel.dropped[0].index, "doc_verdict" in driver.llm.requests[2].rendered, "[2/2] L2" in render_report_markdown(report)) == ("stop", 0, True, True)
    with pytest.raises(DocReviewError, match="dropped"):
        await run_doc_review(driver_for(path.parent, [failure, failure]), **specs)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change,error", [({"panel_count": 1}, "panel_count"), ({"params": {}}, "PHASE"), ({"document_name": "reviews/old.md"}, "reviews"), ({"render_artifacts": [IsolatedInput("x", b"x")]}, "sha256")]
)
async def test_invalid_inputs(specs, change, error):
    with pytest.raises(DocReviewError, match=error):
        await run_doc_review(None, **(specs | change))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "old,new,error",
    [("Role: inspect", "Role: other", "Role: inspect"), ("isolated: true", "isolated: false", "isolated"), ("[document]", "[stage.9]", "earlier"), ("count: 1", "count: 2", "synthesis")],
)
async def test_lens_mistakes(specs, old, new, error):
    path = specs["doc_specs_dir"] / "demo.md"
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(DocReviewError, match=error):
        await run_doc_review(driver_for(path.parent, [sample("first", "a"), sample("second", "b")]), **specs)


@pytest.mark.asyncio
async def test_failed_member_stops_before_synthesis(specs):
    with pytest.raises(DocReviewError, match="inspect failed.*distinct id"):
        await run_doc_review(driver_for(specs["specs_dir"], [sample("repeat", "aa")] * 3), **specs)
