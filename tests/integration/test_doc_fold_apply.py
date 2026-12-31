"""Run the shipped fold prompt with in-memory files and a scripted provider."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test that lints and resolves the shipped doc_fold spec and trigger, then runs fold and apply-review with in-memory files and a scripted provider to check isolated dispatch, retry and proposal output.
# relates: [clutch/docs_agent/docset.py, clutch/docs_agent/facets.py, clutch/docs_agent/fold.py, clutch/providers.py, clutch/specs/__init__.py]
# owner: engine
# verified: 7a8964d2
# hash: 436f1159b3827d49684c30c7f8a5a56443660a4e7c062a45fe008d1b9f9958c6

import json
from pathlib import Path

import pytest

from clutch.docs_agent import docset, fold
from clutch.docs_agent.facets import load_trigger
from clutch.providers import spec_version
from clutch.specs import lint_spec, load_spec, spec_relpath
from tests.unit.test_doc_derive import MANIFEST, SOURCE
from tests.unit.test_doc_fold_apply import CUT, REPLY
from tests.unit.test_doc_review_runner import driver_for


def test_shipped_fold_spec_and_trigger_resolve():
    text = (Path(__file__).resolve().parents[2] / "clutch/specs/doc/fold.md").read_text()
    # Flat-file routing or an unregistered surface breaks lint, version lookup or trigger resolution.
    assert lint_spec(text) == []
    meta = load_spec(text).meta
    assert (meta.llm_surface, meta.tier, meta.effort, meta.version, spec_relpath("doc_fold"), spec_version("doc_fold"), load_trigger("fold").applies_to) == (
        "doc_fold",
        "high",
        "high",
        "1.0",
        "doc/fold.md",
        "1.0",
        ["doc_fold"],
    )


@pytest.mark.asyncio
async def test_fold_and_apply_with_shipped_spec_and_scripted_driver(monkeypatch):
    root = Path("/virtual-docset")
    manifest = root / "docset.yaml"
    derived = root / "overview.md"
    report = root / "reviews/cut.md"
    data = docset.parse_docset(MANIFEST)
    data.derived.append(docset.DerivedDoc(path=derived.name, facets={}, built_from=docset.BuiltFrom(sections={}), hash=docset.hash_bytes(b"original")))
    original = docset.dump_docset(data)
    files = {manifest: original, root / "plan.md": SOURCE, derived: "edited", report: "Refuse export", root / "reviews/other.md": "private", root / "CLAUDE.md": "private"}
    read = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda path, **kw: files[path] if path.is_relative_to(root) else read(path, **kw))
    monkeypatch.setattr(Path, "read_bytes", lambda path: files[path].encode())
    monkeypatch.setattr(Path, "exists", lambda path: path in files)
    monkeypatch.setattr(fold, "atomic_write", files.__setitem__)
    driver = driver_for(root, [json.dumps(dict(patch="bad", summary="Invalid")), REPLY, CUT])
    first = await fold.fold_derived(driver, derived, manifest_path=manifest, clock=driver.clock)
    second = await fold.apply_review_report(driver, report, manifest_path=manifest, clock=driver.clock)
    # Non-isolated dispatch, no retry, or staging the entire review history changes this trace.
    assert [(r.surface, r.isolated, [i.rel_path for i in r.isolated_inputs]) for r in driver.llm.requests] == [
        ("doc_fold", True, ["plan.md", "overview.md"]),
        ("doc_fold", True, ["plan.md", "overview.md"]),
        ("doc_fold", True, ["plan.md", "review-report.md"]),
    ]
    # A shared mode, missing retry findings or a raw model patch loses the review disposition.
    assert (
        "doc_patch" in driver.llm.requests[1].rendered,
        "\nfold\n" in driver.llm.requests[1].rendered,
        "\napply\n" in driver.llm.requests[2].rendered,
        files[manifest],
        files[root / "plan.md"],
        "+New scope" in files[root / first.patch_path],
        "+- No export" in files[root / second.patch_path],
        [json.loads(files[root / r.proposal_path])["kind"] for r in (first, second)],
    ) == (True, True, True, original, SOURCE, True, True, ["fold", "apply"])
