# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration tests checking that the shipped doc/lens.md spec resolves to the doc_review surface and that the shipped prompt retries a synthesis reply that fails accounting, keeping isolated inputs.
# relates: [clutch/docs_agent/facets.py, clutch/docs_agent/review.py, clutch/providers.py, clutch/specs/__init__.py, tests/unit/test_doc_review_runner.py]
# owner: engine
# verified: 1c4f95ac
# hash: 6c64304a6fc9345d812c27975aaaa526e277635b99e6159150628d8f19d571fd
import json
from pathlib import Path

import pytest

from clutch.docs_agent import facets
from clutch.docs_agent.facets import parse_facet
from clutch.docs_agent.review import run_doc_review
from clutch.providers import spec_version
from clutch.specs import lint_spec, load_spec, spec_relpath
from tests.unit.test_doc_review_runner import driver_for


def test_shipped_lens_resolution():
    path = Path(__file__).resolve().parents[2] / "clutch/specs/doc/lens.md"
    text = path.read_text()
    assert lint_spec(text) == []
    meta = load_spec(text).meta
    assert (spec_relpath("doc_review"), meta.llm_surface, meta.tier, meta.effort, meta.version, spec_version("doc_review")) == ("doc/lens.md", "doc_review", "high", "high", "1.0", "1.0")


@pytest.mark.asyncio
async def test_shipped_prompt_retries_missing_member_in_isolation(monkeypatch):
    facet = parse_facet(
        "review/demo",
        """---
facet: review/demo
version: "1"
summary: Check goals
applies_to: [review]
verdicts: [hold, ready]
stages:
  - {role: inspect, count: 2, isolated: true, sees: [document]}
  - {role: combine, count: 1, isolated: true, sees: [stage.0]}
---
## Role: inspect
Check goals
## Role: combine
Reconcile issues
""",
    )
    monkeypatch.setattr(facets, "load_facet", lambda *a, **kw: facet)
    sample = '{"summary":"gap","findings":[{"code":"goal","location":"Goals","message":"unclear","id":"a","paved_road":"clarify"}]}'
    repaired = dict(summary="repair", verdict="hold", clusters=[], dropped=[dict(finding_id=f"m{i}:a", reason="opinion") for i in range(2)])
    driver = driver_for(Path("/state"), [sample, sample, json.dumps(dict(repaired, dropped=[])), json.dumps(repaired)])
    report = await run_doc_review(driver, "demo", "goals.md", "# Goals")
    a, b, first, retry = driver.llm.requests
    assert [(r.isolated, [i.rel_path for i in r.isolated_inputs]) for r in (a, b, first, retry)] == [(True, ["goals.md"])] * 2 + [
        (True, ["stage-0/member-0.json", "stage-0/member-1.json", "stage-0/panel-union.json"])
    ] * 2
    assert ("doc_accounting" in retry.rendered, report.verdict, [d.finding_id for d in report.dropped]) == (True, "hold", ["m0:a", "m1:a"])
