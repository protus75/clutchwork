"""Exercise the installed Automatable prompts and authoring bundle."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration tests for the installed review/automatable lens: facet stages and verdicts, the shipped authoring contract digest built from host-authoring.md and the ticket templates, and a full three-author run through to synthesis.
# relates: [clutch/docs_agent/automatable.py, clutch/docs_agent/facets.py, clutch/docs_agent/review.py, clutch/tickets.py]
# owner: engine
# verified: 08c7ea4c
# hash: bcfa54b9314cd1f0262cfb31beca12713393f8597cfb9d0233ded98609c935f2

import hashlib
import json
from pathlib import Path

import pytest

from clutch.docs_agent.automatable import build_authoring_contract
from clutch.docs_agent.facets import load_facet, resolve_selection
from clutch.docs_agent.review import run_doc_review
from clutch.tickets import KINDS, template
from tests.unit.test_doc_lens_automatable import TEXT, author
from tests.unit.test_doc_review_runner import driver_for

ROOT = Path(__file__).resolve().parents[2]


def test_installed_lens():
    lens = load_facet("review/automatable")
    # A direct lookup alone would miss an inapplicable lens or misordered lint stage.
    assert (resolve_selection("review", {"review": "automatable"})[1], lens.version, [(s["role"], s.get("kind", "llm")) for s in lens.stages], lens.verdicts) == (
        [lens],
        "1.0",
        [("dry_run_author", "llm"), ("ticket_lint", "mechanical"), ("synthesis", "llm")],
        ["AUTOMATABLE", "AUTOMATABLE-WITH-GATES", "NOT AUTOMATABLE AS WRITTEN"],
    )


def test_shipped_contract():
    file, digest = build_authoring_contract()
    guide = (ROOT / "clutch/docs/host-authoring.md").read_bytes()
    # Reject a guide-only digest or a missing kind.
    assert (file.content.startswith(guide), [k for k in KINDS if template(k).encode() in file.content], digest) == (True, list(KINDS), hashlib.sha256(file.content).hexdigest())


@pytest.mark.asyncio
async def test_shipped_run():
    draft = author(("export", "export", TEXT.replace("plan.md", "README.md"), ["test"])).model_dump_json()
    driver = driver_for(Path("/state"), [draft] * 3 + ['{"verdict":"AUTOMATABLE","summary":"covered","clusters":[]}'])
    report = await run_doc_review(driver, "automatable", "plan.md", "# Export", params={"PHASE_SCOPE": "release one"}, repo=ROOT)
    *authors, synthesis = driver.llm.requests
    evidence = json.loads(synthesis.isolated_inputs[-1].content)
    # An unresolved prompt, a missing author, or counting votes outside the staged evidence must fail.
    assert ([(r.isolated, "release one" in r.rendered, "authoring-contract.md" in r.rendered) for r in authors], evidence["deliverable_coverage"], report.automation_ratio, report.verdict) == (
        [(True, True, True)] * 3,
        {"export": 3},
        1.0,
        "AUTOMATABLE",
    )
