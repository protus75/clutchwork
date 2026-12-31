"""Exercise shipped draft instructions and the interactive CLI prompt."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration tests for the shipped doc_draft spec metadata, the doc-plan guided prompt CLI, and drafting with a scripted provider that publishes the canonical document and docset manifest.
# relates: [clutch/__main__.py, clutch/docs_agent/docset.py, clutch/docs_agent/draft.py, clutch/providers.py, clutch/specs/__init__.py]
# owner: engine
# verified: cb7fd595
# hash: 334df0d059b4a0a155360f01f31e54fb194fb337cf173b8eaa01a1ca7149e401

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch import __main__ as cli
from clutch.docs_agent import docset, draft
from clutch.providers import spec_version
from clutch.specs import lint_spec, load_spec, spec_relpath
from tests.unit.test_doc_review_runner import driver_for

SPECS = Path(__file__).resolve().parents[2] / "clutch/specs"


def test_draft_spec():
    text = (SPECS / "doc/draft.md").read_text()
    # A flat spec lookup, unregistered surface or wrong tier breaks routing.
    meta = load_spec(text).meta
    assert (lint_spec(text), meta.llm_surface, meta.tier, meta.effort, spec_relpath("doc_draft"), spec_version("doc_draft")) == ([], "doc_draft", "high", "high", "doc/draft.md", "1.0")


def test_guided_prompt(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_config", lambda *a, **kw: SimpleNamespace(ask_notes=None))
    for args, files in [([], "(none supplied)"), (["notes.md", "extra.md"], "- notes.md\n- extra.md")]:
        rc = cli.main(["prompt", "doc-plan", *args], env={})
        text = capsys.readouterr().out
        # A ticket prompt rejects these operands. A generic prompt loses the plan facet or handoff.
        assert (rc, all(part in text for part in (files, (SPECS / "doc/facets/type/plan.md").read_text(), "one question at a time", "## Open decisions", "clutch doc draft"))) == (0, True)


@pytest.mark.asyncio
async def test_shipped_draft_with_scripted_provider(fake_fs, monkeypatch):
    root = Path("/virtual-draft")
    fake_fs.write(root / "notes", b"Scope")
    monkeypatch.setattr(Path, "is_file", lambda path: path in fake_fs.files)
    files = {}
    for module in (draft, docset):
        monkeypatch.setattr(module, "atomic_write", files.__setitem__)
    text = "# Guide\n## Scope\nDetails"
    driver = driver_for(root, [json.dumps(dict(markdown=text, summary="guide"))])
    result = await draft.draft_document(driver, root, ["notes"], root, fake_fs, type_tag="overview", audience_tag="user", canonical_name="guide.md", specs_dir=SPECS, doc_specs_dir=SPECS / "doc")
    (request,) = driver.llm.requests
    canonical = docset.parse_docset(files[root / "docset.yaml"]).canonical
    # Ignoring selected facets or hardcoding the default plan filename breaks the prompt or the published manifest.
    assert (request.surface, all(value in request.rendered for value in ("type/overview", "audience/user", "sources/notes")), canonical.path, files[root / canonical.path], result.summary) == (
        "doc_draft",
        True,
        "guide.md",
        text,
        "guide",
    )
