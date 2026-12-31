"""Mechanical review stages with isolated synthetic specs and dry-run drafts."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for mechanical doc-review stages and the automatable ticket_lint stage: stage kind parsing, the mechanical prepass, lint findings, dependency cycles, scratch staging through the filesystem seam, consensus coverage, and deep review.
# relates: [clutch/docs_agent/automatable.py, clutch/docs_agent/facets.py, clutch/docs_agent/review.py, clutch/llm.py, clutch/seams.py]
# owner: engine
# verified: 08c7ea4c
# hash: 1b799a08b81d7a4078f2bc0823c3be647cb7131640425c23141dc883b898588d

import hashlib
import json
from unittest.mock import Mock

import pytest

from clutch.docs_agent.automatable import AutomatableAuthorReply, run_ticket_lint_stage
from clutch.docs_agent.facets import FacetError, parse_facet
from clutch.docs_agent.review import DocReviewError, render_report_markdown, run_doc_review
from clutch.llm import IsolatedInput
from clutch.seams import LocalFileSystem
from tests.unit.test_doc_review_runner import driver_for
from tests.unit.test_doc_review_runner import specs as specs

PREPASS = """---
facet: review/demo
version: "1"
summary: demo
applies_to: [review]
params: {GUIDE: guide}
verdicts: [pass]
stages:
  - {role: measure, count: 1, isolated: true, sees: [document], kind: mechanical}
  - {role: inspect, count: 1, isolated: true, sees: [document, stage.0], kind: llm}
---
## Role: inspect
Review
"""


def test_kinds():
    # Reject open vocabulary, extra keys and zero-count mechanical stages.
    assert [s["kind"] for s in parse_facet("review/demo", PREPASS).stages] == ["mechanical", "llm"]
    for invalid in (PREPASS.replace("mechanical", "bogus"), PREPASS.replace("mechanical", "mechanical, extra: true"), PREPASS.replace("count: 1", "count: 0", 1)):
        with pytest.raises(FacetError):
            parse_facet("review/demo", invalid)


@pytest.mark.asyncio
async def test_prepass(specs, tmp_path):
    (tmp_path / "doc/demo.md").write_text(PREPASS)
    driver = driver_for(tmp_path, ['{"summary":"done","verdict":"pass","findings":[]}'])
    specs.update(guide_text="guide")
    with pytest.raises(DocReviewError, match="mechanical_stages"):
        await run_doc_review(driver, **specs)

    facts = IsolatedInput("stage-0/mechanical-facts.json", b'{"links":7}')
    calls = []

    def measure(**kwargs):
        calls.append((len(driver.llm.requests), [i.rel_path for i in kwargs["inputs"]]))
        return [facts], {"links": 7}, None

    report = await run_doc_review(driver, mechanical_stages={"measure": measure}, **specs)
    # A guide parameter alone must not leak the contract. Only inspect calls the model.
    [request] = driver.llm.requests
    assert (calls, list(request.isolated_inputs), report.mechanical_facts, report.stages[0].model_dump()) == (
        [(0, ["plan.md"])],
        [IsolatedInput("plan.md", specs["document_text"].encode()), facts],
        {"links": 7},
        dict(role="measure", members=[], panel=None, verdict=None),
    )


TEXT = """---
state: draft
source: human
priority: P2
kind: feature
---
## Depends on
none
## Context
- plan.md
## Goal / Why
Support export
## Boundary contract
none
- reason: Internal export only
## Scope in / Scope out
Export only
## Scope fence
- src
## Acceptance criteria
1. `./dev.py test` checks export
## Verification
```
./dev.py test
```
## Definition of rejected
Missing rows
## Time budget
- expected: 10m
- stuck: 20m
"""


def author(*rows):
    return AutomatableAuthorReply(
        summary="drafts",
        findings=[],
        tickets=[dict(stem=s, deliverable=d, markdown=t) for s, d, t, _ in rows],
        oracle_ledger=[dict(ticket_stem=s, criterion="export", oracle=o, how="check rows") for s, _, _, oracles in rows for o in oracles],
        human_gate_ledger=[dict(step="sign in", section="Access", gate_class="credential", placement="first")],
        invented_decisions_ledger=[],
    )


def lint(root, *authors, repo=None, scratch_root=None, fs=None):
    return run_ticket_lint_stage(
        index=1,
        role="ticket_lint",
        inputs=[],
        prior_replies={"stage.0": authors},
        document_name="plan.md",
        document_text="export",
        repo=repo,
        scratch_root=scratch_root,
        fs=fs or LocalFileSystem(),
        deep=False,
        driver=driver_for(root, []),
        specs_dir=root,
        tier="high",
        run_seq=1,
        guide_sha256="abc",
    )


@pytest.mark.asyncio
async def test_real_lint(tmp_path):
    (tmp_path / "plan.md").write_text("export")
    drafts = author(
        ("zulu", "export", TEXT, ["test", "none"]),
        ("alpha", "import", TEXT.replace("- src", "- src/load"), ["test"]),
        ("budget", "split", TEXT.replace("20m", "21m").replace("- src", "- other"), ["lint"]),
        ("absent", "goal", TEXT.replace("## Goal / Why\nSupport export\n", ""), []),
        ("missing", "context", TEXT.replace("plan.md", "unknown.md"), []),
    )
    _, facts, _ = await lint(tmp_path, drafts, repo=tmp_path)
    [data] = facts["author_sets"]
    # Prefix overlap in reverse author order, disjoint parsed budget failure and two parse errors.
    assert {k: v for k, v in data.items() if k != "tickets"} == dict(
        ticket_count=5, lint_clean_count=2, oracle_counts={"test": 2, "none": 1, "lint": 1}, human_gate_counts={"credential": 1}, overlap_count=1, overlapping_pairs=[["alpha", "zulu"]]
    )
    assert [r["findings"][0]["message"] for r in data["tickets"][2:]] == [
        "`## Time budget` stuck 21m is not twice expected 10m",
        "missing or empty body section `## Goal / Why`",
        "`## Context` path 'unknown.md' does not exist as a file",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("section", ["Depends on", "Runs before"])
async def test_cycles(tmp_path, section):
    def edge(target):
        return TEXT.replace("none", ("none\n## Runs before\n" if section == "Runs before" else "") + f"- {target}", 1)

    _, facts, _ = await lint(tmp_path, author(("left", "a", edge("right"), []), ("right", "b", edge("left"), [])), scratch_root=tmp_path)
    # Unknown-stem errors would mask missing graph edges.
    assert [r["findings"][0]["message"].split(":")[0] for r in facts["author_sets"][0]["tickets"]] == [f"`## {section}` closes a cycle"] * 2


@pytest.mark.asyncio
async def test_scratch_and_consensus(tmp_path):
    rows = [
        ("good", " Export ", TEXT, ["test"]),
        ("bad", "broken", TEXT.replace("20m", "21m"), ["test"]),
        ("manual", "manual", TEXT, ["test", "none"]),
        ("empty", "empty", TEXT, []),
        ("split", "split", TEXT, ["test"]),
        ("more", "split", TEXT, ["none"]),
    ]
    first = author(*rows, ("solo", "solo", TEXT, ["test"]))
    with pytest.raises(DocReviewError, match="repo.*scratch_root"):
        await lint(tmp_path, first)
    # One surviving author can establish coverage without a second vote.
    _, _, solo_ratio = await lint(tmp_path, first, scratch_root=tmp_path)
    assert solo_ratio == 2 / 6
    fs = Mock(wraps=LocalFileSystem())
    _, facts, ratio = await lint(tmp_path, first, author(*rows[1:], ("other", "EXPORT", TEXT, ["command"])), author(("third", "third", TEXT, ["test"])), scratch_root=tmp_path, fs=fs)
    scratch = fs.mkdir.call_args.args[0]
    # A different staging root, raw writes or retained plan would escape the seam.
    assert (scratch.parent, scratch.name.startswith("ticket-lint-"), fs.write.call_args.args, fs.rmtree.call_args.args, list(tmp_path.iterdir())) == (
        tmp_path,
        True,
        (scratch / "plan.md", b"export"),
        (scratch,),
        [],
    )
    # Require two votes, all sibling tickets clean and a nonempty ledger without none.
    assert (facts["deliverable_coverage"], ratio) == ({"export": 2, "broken": 0, "manual": 0, "empty": 0, "split": 0, "solo": 1, "third": 1}, 1 / 7)


@pytest.mark.asyncio
@pytest.mark.parametrize("deep", [False, True])
async def test_deep(specs, tmp_path, deep):
    doc = tmp_path / "doc"
    (doc / "demo.md").write_text(
        PREPASS.split("stages:")[0]
        + """stages:
  - {role: dry_run_author, count: 2, isolated: true, sees: [guide, document]}
  - {role: ticket_lint, count: 1, isolated: true, sees: [stage.0], kind: mechanical}
  - {role: synthesis, count: 1, isolated: true, sees: [stage.1, stage.0]}
---
## Role: dry_run_author
Read <GUIDE>
## Role: synthesis
Compare
"""
    )
    for surface, keys in [("implement", ["ticket", "context", "related_files", "retry_findings"]), ("requisition_review", ["ticket", "context", "prior_review"])]:
        spec = (doc / "lens.md").read_text().replace("llm_surface: doc_review", f"llm_surface: {surface}")
        blocks = "\n".join(f"<<clutch-data:begin {key}>>\n{{{{{key}}}}}\n<<clutch-data:end {key}>>" for key in keys)
        (tmp_path / f"{surface}.md").write_text(spec.split("## Inputs")[0] + "## Inputs\n" + blocks + "\n## Output format" + spec.split("## Output format")[1])
    repo = tmp_path / "host"
    repo.mkdir()
    (repo / "plan.md").write_text("host only")
    draft = author(("clean", "export", TEXT, ["test"]), ("fail", "import", TEXT.replace("20m", "21m"), ["lint"])).model_dump_json()
    reviews = ['{"verdict":"approve","summary":"ok","findings":[]}'] * 2 if deep else []
    driver = driver_for(tmp_path, [draft, draft, *reviews, '{"summary":"done","verdict":"pass","clusters":[]}'])
    report = await run_doc_review(driver, **specs, repo=repo, guide_text="rules", deep=deep)
    a, b, *middle, last = driver.llm.requests
    # A leaked guide, skipped model review or any host writes change this observation.
    assert ([r.isolated_inputs[0] for r in (a, b)], [i.rel_path for i in last.isolated_inputs], [(r.surface, r.subject, "host only" in r.rendered) for r in middle], list(repo.iterdir())) == (
        [IsolatedInput("authoring-contract.md", b"rules")] * 2,
        ["stage-1/mechanical-facts.json", "stage-0/member-0.json", "stage-0/member-1.json", "stage-0/panel-union.json"],
        [("requisition_review", "clean", True)] * len(reviews),
        [repo / "plan.md"],
    )
    digest = hashlib.sha256(b"rules").hexdigest()
    markdown = render_report_markdown(report)
    # An invalid draft sent to review_ticket gets a snag before any model request.
    # Check both tickets in each set so that extra review cannot hide in the call count.
    assert (
        json.loads(last.isolated_inputs[0].content),
        report.guide_sha256,
        report.automation_ratio,
        [line for line in markdown.splitlines() if line.startswith(("Guide SHA", "Automation ratio"))],
        [[t["review_verdict"] for t in s["tickets"]] for s in report.mechanical_facts["author_sets"]],
    ) == (report.mechanical_facts, digest, 0.5, [f"Guide SHA-256: {digest}", "Automation ratio: 0.50"], [["approve" if deep else None, None]] * 2)
