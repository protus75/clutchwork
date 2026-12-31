"""Exercise shipped derivation instructions with in-memory document files."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the shipped doc/derive.md spec and derive trigger resolve, then runs derive_document end to end on an in-memory docset with a scripted driver to verify isolated derive/review inputs, rendered prompts, written spec and recorded fidelity report.
# relates: [clutch/docs_agent/derive.py, clutch/docs_agent/docset.py, clutch/docs_agent/facets.py, clutch/providers.py, clutch/specs/__init__.py]
# owner: engine
# verified: 98f82808
# hash: c17eca20c788a28e26dad3a5558a5aa8d563c78133969ce22ffba96af27f4f7c

from pathlib import Path

import pytest

from clutch.docs_agent import derive, docset
from clutch.docs_agent.facets import load_trigger
from clutch.providers import spec_version
from clutch.specs import lint_spec, load_spec, spec_relpath
from tests.unit.test_doc_derive import DRAFT, MANIFEST, SOURCE, audit, draft
from tests.unit.test_doc_review_runner import driver_for


def test_shipped_derive_spec_and_trigger_resolve():
    text = (Path(__file__).resolve().parents[2] / "clutch/specs/doc/derive.md").read_text()
    # Missing registration or a fallback to the flat surface filename breaks routing.
    assert lint_spec(text) == []
    meta = load_spec(text).meta
    assert (meta.llm_surface, meta.tier, meta.effort, meta.version, spec_relpath("doc_derive"), spec_version("doc_derive"), load_trigger("derive").applies_to) == (
        "doc_derive",
        "high",
        "high",
        "1.0",
        "doc/derive.md",
        "1.0",
        ["doc_derive", "doc_review"],
    )


@pytest.mark.asyncio
async def test_derive_document_with_shipped_specs_and_scripted_driver(monkeypatch):
    root = Path("/virtual-docset")
    manifest = root / "docset.yaml"
    files = {manifest: MANIFEST, root / "plan.md": SOURCE}
    read = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda path, **kw: files[path] if path.is_relative_to(root) else read(path, **kw))
    monkeypatch.setattr(Path, "read_bytes", lambda path: files[path].encode())
    for module in (derive, docset):
        monkeypatch.setattr(module, "atomic_write", files.__setitem__)
    driver = driver_for(root, [draft(), audit()])
    result = await derive.derive_document(driver, manifest, "spec", "developer", clock=driver.clock)
    first, last = driver.llm.requests
    # Running either stage in the checkout or sharing its inputs breaks isolation.
    assert [(r.surface, r.isolated, [i.rel_path for i in r.isolated_inputs]) for r in driver.llm.requests] == [
        ("doc_derive", True, ["plan.md"]),
        ("doc_review", True, ["plan.md", "spec.md", "protected-regions-diff.json"]),
    ]
    # A generic reviewer omits the compression role and its schema, or sees unresolved placeholders.
    assert (
        "Preserve obligations, uncertainty and protected text" in first.rendered,
        "original design document at plan.md" in last.rendered,
        "compressed specification at spec.md" in last.rendered,
        "Give coverage and counts" in last.rendered,
        files[root / "spec.md"],
        docset.load_docset(manifest).derived[0].fidelity.report,
    ) == (True, True, True, True, DRAFT, result.fidelity_report)
