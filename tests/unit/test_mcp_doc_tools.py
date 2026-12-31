"""Exercise document tools through the MCP boundary with an isolated driver."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the clutch_doc_* MCP tools (status, review, derive, fold, render) and the docsets snapshot, using a fake doc driver and fixtures for docset drift states and refusals.
# relates: [clutch/docs_agent/derive.py, clutch/docs_agent/docset.py, clutch/docs_agent/facets.py, clutch/docs_agent/fold.py, clutch/docs_agent/review.py]
# owner: engine
# verified: f2e70d7b
# hash: c81674499eaaf61259ebbb6759b60037b6e5c370ba757ae90d6c72703aa7e372

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from clutch import mcp, observe
from clutch.docs_agent import derive, docset, facets, fold, review
from tests.config_helpers import VALID
from tests.fakes import FakeExec
from tests.git_fake import GitFake

SOURCE = "# Plan\nOriginal\n"
BOOK = "docs/book/"
MANIFEST = BOOK + "docset.yaml"


def book(root):
    folder = root / BOOK
    folder.mkdir(parents=True)
    (folder / "plan.md").write_text(SOURCE)
    docs = []
    for name in ("same", "old", "edited"):
        path = name + ".md"
        (folder / path).write_text("changed" if name == "edited" else "copy")
        docs.append(
            dict(
                path=path,
                facets=dict(type="overview", audience="developer"),
                hash=docset.hash_bytes(b"copy"),
                built_from=dict(sections=docset.hash_markdown_sections("# Plan\nEarlier" if name == "old" else SOURCE)),
            )
        )
    (folder / "page.html").write_text("edited")
    docset.write_docset(
        root / MANIFEST,
        dict(
            schema=docset.DOCSET_SCHEMA,
            canonical=dict(path="plan.md", facets=dict(type="plan", audience="developer")),
            derived=docs,
            render_artifacts=[dict(path="page.html", kind="built_html", sha256="sha256:" + "a" * 64)],
        ),
    )
    return folder


def server_for(root, calls=None):
    if calls is not None:
        (root / "tickets").mkdir()
        (root / "config.yaml").write_text(VALID)

    async def stage(stage, _, **kwargs):
        artifacts = {
            "doc_fold": fold.FoldReply(summary="Update", patch="--- plan.md\n+++ plan.md\n@@ -2 +2 @@\n-Original\n+Accepted\n", meaning_changes=["Update"]),
            "doc_derive": derive.DeriveReply(markdown="# Overview\nNew", used_sections=["plan"], summary="Overview"),
            "doc_review": review.PanelistReply(summary="Matches", verdict="LOSSLESS", findings=[]),
        }
        return SimpleNamespace(outcome="ok", artifact=artifacts[stage.surface], cost=SimpleNamespace(provider="test", model="fake"))

    async def run(checkout, fn):
        if calls is None:
            raise AssertionError("mechanical action invoked a driver")
        calls.append(checkout.repo)
        return await fn(SimpleNamespace(journal=SimpleNamespace(read=list), run=stage))

    return mcp.ClutchMCPServer(
        default_cwd=root,
        env={"XDG_CONFIG_HOME": str(root)},
        exec_factory=FakeExec,
        git_factory=lambda *a, **kw: GitFake(rev_parse="abc"),
        clock=lambda: datetime(2026, 1, 2, tzinfo=UTC),
        doc_driver_runner=run,
    )


def call(server, name, **args):
    return server.dispatch("tools/call", dict(name="clutch_doc_" + name, arguments=args))


def refusal(server, name, code, **args):
    reply = call(server, name, **args)
    error = reply["structuredContent"]
    # Catch success envelopes and generic exception codes without recovery guidance.
    assert (reply.get("isError"), error.get("code"), bool(error.get("message")), bool(error.get("paved_road"))) == (True, code, True, True)


def test_doc_tools_in_catalog_and_visibility(tmp_path):
    tools = server_for(tmp_path).dispatch("tools/list", {})["tools"]
    # Catch app-only registration or an omitted tool.
    assert {t["name"]: t["_meta"]["ui"]["visibility"] for t in tools if t["name"].startswith("clutch_doc_")} == {
        "clutch_doc_" + name: ["model", "app"] for name in ("status", "review", "derive", "fold", "render")
    }


def test_clutch_doc_status_discovers_docsets_and_refuses_missing_path(tmp_path):
    book(tmp_path)
    server = server_for(tmp_path)
    report = call(server, "status")["structuredContent"]["docsets"]
    # Reject collapsed drift states or scanning the wrong directory.
    assert [(d["path"], d["state"]) for d in report[0]["derived"]] == [("same.md", "current"), ("old.md", "stale"), ("edited.md", "diverged")]
    refusal(server, "status", "doc_status_error", paths=["missing"])
    refusal(server, "status", "invalid_repo", repo=" ")


def test_clutch_doc_review_uses_driver_seam_and_maps_errors(tmp_path, monkeypatch):
    book(tmp_path)
    calls = []
    server = server_for(tmp_path, calls)
    args = dict(path=BOOK + "plan.md", lens="scope", panel=3, params={"goal": "test"})
    refusal(server, "review", "doc_review_error", **{**args, "lens": "unknown"})
    refusal(server, "review", "doc_review_error", **{**args, "path": "absent"})
    report = review.DocReviewReport(lens="scope", document_name="plan.md", summary="Clear", verdict="PASS", clusters=[], stages=[])
    mock = AsyncMock(return_value=report)
    monkeypatch.setattr(review, "run_doc_review", mock)
    result = call(server, "review", **args)["structuredContent"]
    # Catch dropped parameters, full path leakage, extra preflight on missing input or missing Markdown.
    assert (calls, mock.call_args.args[1:], mock.call_args.kwargs, result) == (
        [tmp_path] * 2,
        ("scope", "plan.md", SOURCE),
        dict(params=args["params"], panel_count=3),
        dict(report=report.model_dump(), markdown=review.render_report_markdown(report)),
    )


def test_clutch_doc_derive_single_stale_and_validation_refusals(tmp_path):
    book(tmp_path)
    calls = []
    server = server_for(tmp_path, calls)
    for args in (dict(type="plan"), dict(audience="developer"), *(dict(stale=True, **{k: "x"}) for k in ("type", "audience", "out"))):
        refusal(server, "derive", "invalid_arguments", docset=MANIFEST, **args)
    single = call(server, "derive", docset=MANIFEST, type="overview", audience="developer", out="custom.md")["structuredContent"]
    stale = call(server, "derive", docset=MANIFEST, stale=True)["structuredContent"]
    # Catch ignored out, rebuilding current copies, or launching a driver for invalid selections.
    assert (single["derived_path"], [r["derived_path"] for r in stale["rebuilt"]], calls) == ("custom.md", ["old.md"], [tmp_path] * 2)
    refusal(server, "derive", "doc_derive_error", docset="absent", stale=True)


def test_clutch_doc_fold_actions_and_mechanical_accept_reject(tmp_path):
    folder = book(tmp_path)
    calls = []
    server = server_for(tmp_path, calls)
    args = dict(action="fold", path=BOOK + "edited.md")
    refusal(server, "fold", "invalid_arguments", patch="patch", **args)
    for base in ("AGENTS.md", "reviews/base.md"):
        (tmp_path / base).parent.mkdir(exist_ok=True)
        (tmp_path / base).write_text("before")
        refusal(server, "fold", "doc_fold_error", base=base, **args)
    proposal = call(server, "fold", **args)["structuredContent"]
    (folder / "reviews/report.md").write_text("Update")
    apply = call(server, "fold", action="apply", path=BOOK + "reviews/report.md", docset=MANIFEST)["structuredContent"]
    (tmp_path / "config.yaml").unlink()
    rejected = call(server, "fold", action="reject", path=proposal["proposal_path"])["structuredContent"]
    before = (folder / "plan.md").read_text()
    accepted = call(server, "fold", action="accept", path=apply["proposal_path"])["structuredContent"]
    # Catch premature canonical writes, swapped decisions, or driver calls for decisions and invalid inputs.
    assert (calls, proposal["kind"], apply["kind"], rejected["canonical_path"], before, accepted["stale_derived"], (folder / "plan.md").read_text()) == (
        [tmp_path] * 2,
        "fold",
        "apply",
        "plan.md",
        SOURCE,
        ["same.md", "old.md", "edited.md"],
        "# Plan\nAccepted\n",
    )


def test_clutch_doc_render_html_markdown_and_pdf_refusal(tmp_path):
    folder = book(tmp_path)
    server = server_for(tmp_path)
    args = dict(input=BOOK + "plan.md", repo=str(tmp_path))
    html = call(server, "render", format="html", theme="dark", **args)["structuredContent"]
    md = call(server, "render", format="markdown", **args)["structuredContent"]
    # Catch raw text in place of styled HTML or a path in place of inline Markdown.
    text = (folder / "plan.html").read_text()
    assert (html["theme"], "<style>" in text, "<p>Original</p>" in text, md["content"]) == ("dark", True, True, SOURCE)
    refusal(server, "render", "doc_render_error", format="pdf", **args)
    refusal(server, "render", "doc_render_error", format="markdown", theme="light", **args)


def test_empty_snapshot_skips_facet_loading(tmp_path):
    # Catch eager spec reads or placeholder entries when the Documents panel is hidden.
    with patch.object(facets, "list_facets", side_effect=AssertionError("unexpected facet lookup")):
        assert observe.docsets_snapshot(tmp_path)["items"] == []


def test_observe_docsets_snapshot_states_facets_and_malformed_manifest(tmp_path):
    book(tmp_path)
    (tmp_path / "docs/docset.yaml").write_text("[")
    docs = observe.docsets_snapshot(tmp_path)
    item, bad = docs["items"]
    tags = facets.FACET_TAGS
    # Catch aborting after a malformed manifest, confusing stale with diverged or dropping artifact drift.
    assert ("docset.yaml" in bad["error"], item["hasStale"], [d["canFold"] for d in item["derived"]], docs["counts"]) == (
        True,
        True,
        [False, False, True],
        dict(docsets=2, stale=1, diverged=1, drifted=1),
    )
    # Catch swapping dimensions or allowing themes on Markdown.
    assert (docs["reviewLenses"], docs["renderFormats"], docs["renderThemes"], docs["themeFormats"]) == (sorted(tags["review"]), list(tags["format"]), list(tags["theme"]), ["html", "pdf"])


def test_workspace_documents(tmp_path, monkeypatch):
    folder = book(tmp_path / "project")
    book(tmp_path)
    (tmp_path / "workspace.yaml").write_text("projects:\n  - slug: alpha\n    root_path: " + str(folder.parents[1]))
    server = server_for(tmp_path)
    server.env["CLUTCH_WORKSPACE"] = str(tmp_path)
    monkeypatch.setattr(server, "_workspace_snapshot", lambda project: {"projects": [project]})
    monkeypatch.setattr(observe, "help_payload", lambda: ({}, []))
    snap = server.dispatch("tools/call", dict(name="clutch_app_snapshot", arguments=dict(project="alpha")))["structuredContent"]
    # Catch selecting workspace documents alongside a specific project or scanning only cwd.
    assert [(i["scope"], i["canonicalPath"]) for i in snap["docsets"]["items"]] == [("alpha", str(folder / "plan.md"))]
