"""Check the six November 13 plans through discovery, status and roadmap lookup."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test that six November 13 plans live as docs/<name>/plan.md docsets with valid manifests, healthy `doc status --json` reports, and roadmap plan-path lookup.
# relates: [clutch/__main__.py, clutch/docs_agent/docset.py, clutch/docs_agent/facets.py, clutch/roadmap.py]
# owner: engine
# verified: 62c9d789
# hash: f53aa8fdd4859b100394d1515d1e12ebb61bf76abc2daf9fb4a6571adf448cf4

import json
from pathlib import Path

from clutch.__main__ import main
from clutch.docs_agent.docset import discover_docsets, load_docset
from clutch.docs_agent.facets import resolve_selection
from clutch.roadmap import parse, plan_path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
PLANS = ("document-agent", "parallel-tickets", "training-data", "evidence-trail", "upstream-issue", "gemini-graphics-refactor")


def test_plan_manifests():
    discovered = {path for _, path in discover_docsets(cwd=ROOT)}
    for name in PLANS:
        directory = DOCS / name
        assert (directory / "plan.md").is_file()
        if name != "document-agent":
            assert not (DOCS / f"{name}-plan.md").exists()
        path = directory / "docset.yaml"
        assert path in discovered
        manifest = load_docset(path)
        assert manifest.schema == "clutch.docset/1.0"
        canonical = manifest.canonical
        assert canonical.path == "plan.md"
        assert canonical.sections
        _, facets = resolve_selection("create", canonical.facets)
        assert {facet.key for facet in facets} == {"type/plan", "audience/developer", "tone/default"}


def test_plan_status(capsys):
    assert main(["doc", "status", "--json"], cwd=ROOT) == 0
    reports = {Path(item["docset_dir"]): item for item in json.loads(capsys.readouterr().out)["docsets"]}
    for name in PLANS:
        report = reports[DOCS / name]
        assert report["canonical"]["section_count"] > 0
        for item in report["derived"] + report["render_artifacts"]:
            assert item["state"] != "missing"


def test_roadmap_plan_paths():
    assert parse((DOCS / "roadmap.md").read_text())
    files = {path.relative_to(ROOT).as_posix() for path in DOCS.rglob("*.md") if path.is_file()}
    for name in PLANS:
        if name != "training-data":
            owner = name.split("-")[0] + " plan"
            assert plan_path(owner, files) == f"docs/{name}/plan.md"
