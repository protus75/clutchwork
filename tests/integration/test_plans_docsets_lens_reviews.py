"""Check the November 13 plans' committed reports and isolated review inputs."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks the committed scope and buildability review reports for each migrated plan docset, confirms that run_doc_review gives each panel member an isolated plan input and rejects targets under reviews/, and confirms that doc status lists every reviewed docset with no missing artifacts.
# relates: [clutch/__main__.py, clutch/docs_agent/facets.py, clutch/docs_agent/review.py, clutch/llm.py, tests/integration/test_plans_into_docsets.py]
# owner: engine
# verified: 963a157e
# hash: b56228ebd780c8c6c44930d66e687c5f1316392322e0972aa39879754b3ac4e1

import json
import re
from pathlib import Path

import pytest

from clutch.__main__ import main
from clutch.docs_agent.facets import load_facet
from clutch.docs_agent.review import DocReviewError, run_doc_review
from clutch.llm import IsolatedInput
from tests.integration.test_plans_into_docsets import PLANS
from tests.unit.test_doc_review_runner import driver_for

ROOT = Path(__file__).resolve().parents[2]
PANELS = {"scope": "cut", "buildability": "dry_run"}
SECTIONS = {"Ranked clusters", "Findability", "Low confidence", "Dropped findings", "Disagreements"}


def check_stage(body, minimum):
    # A table elsewhere or rows after a break cannot fill this stage's quorum.
    content = body.strip()
    if minimum > 1:
        agreement, _, content = content.partition("\n\n")
        assert re.fullmatch(r"Agreement: \S.*", agreement)
    table = content.partition("\n\n")[0].splitlines()
    assert table[:2] == ["| Provider | Model | Verdict |", "| --- | --- | --- |"]
    assert len(table[2:]) >= minimum
    for row in table[2:]:
        # Reject partial rows including whitespace-only cells.
        cells = row.split("|")
        assert len(cells) == 5 and cells[0] == cells[-1] == "" and all(cell.strip() for cell in cells[1:-1])


@pytest.mark.parametrize("name", PLANS)
@pytest.mark.parametrize("lens", PANELS)
def test_committed_review(name, lens):
    path = ROOT / "docs" / name / "reviews" / f"{lens}.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert text.strip()
    report = re.sub(r"\A<!-- clutch:meta\b.*?-->\s*", "", text, flags=re.S)
    intro, *parts = re.split(r"^## (.+)$", report, flags=re.M)
    # The summary may itself start with "Verdict:" after the official verdict.
    heading, verdict, *_ = intro.split("\n\n")
    assert heading == f"# {lens} review of plan.md"
    assert verdict in {f"Verdict: {value}" for value in load_facet(f"review/{lens}").verdicts}
    sections = dict(zip(parts[::2], parts[1::2], strict=True))
    assert SECTIONS <= sections.keys()
    check_stage(sections[PANELS[lens]], 3)
    check_stage(sections["synthesis"], 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", PLANS)
@pytest.mark.parametrize("lens", PANELS)
async def test_isolated_plan_review(name, lens):
    plan = (ROOT / "docs" / name / "plan.md").read_text(encoding="utf-8")
    params = {"PHASE_SCOPE": "Ticket breakdown"} if lens == "buildability" else {}
    vote = load_facet(f"review/{lens}").verdicts[0]
    member = json.dumps(dict(summary="read", verdict=vote, findings=[]))
    synthesis = json.dumps(dict(summary="checked", verdict=vote, clusters=[]))
    driver = driver_for(Path("/state"), [member] * 3 + [synthesis])
    with pytest.raises(DocReviewError, match="reviews/"):
        await run_doc_review(driver, lens, f"reviews/{lens}.md", plan, params=params)

    report = await run_doc_review(driver, lens, "plan.md", plan, params=params)
    assert [stage.role for stage in report.stages] == [PANELS[lens], "synthesis"]
    # Catch a skipped member, shared workspace, substituted plan or extra input.
    calls = driver.llm.requests
    assert [(call.isolated, call.isolated_inputs) for call in calls[:-1]] == [(True, (IsolatedInput("plan.md", plan.encode()),))] * 3
    assert calls[-1].isolated


def test_reviewed_plan_status(capsys):
    assert main(["doc", "status", "--json"], cwd=ROOT) == 0
    reports = {Path(item["docset_dir"]): item for item in json.loads(capsys.readouterr().out)["docsets"]}
    for name in PLANS:
        report = reports[ROOT / "docs" / name]
        assert report["canonical"]["section_count"] > 0
        for item in report["derived"] + report["render_artifacts"]:
            assert item["state"] != "missing"
