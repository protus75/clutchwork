"""Drafting with synthetic specs, scripted replies and a fake index."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for document drafting: required-section checks, source and topic resolution, staging collisions, overwrite refusals, retry feedback, the doc draft CLI, the doc-plan MCP prompt and config-free doc subcommands.
# relates: [clutch/__main__.py, clutch/ask.py, clutch/docs_agent/docset.py, clutch/docs_agent/draft.py, clutch/docs_agent/facets.py, clutch/index.py]
# owner: engine
# verified: cb7fd595
# hash: 785f2fed87c8b14fbc0fffc783b27ff936c18f3034ef1c30964a6f90dcafd473

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import __main__ as cli
from clutch import ask, index, mcp
from clutch.docs_agent import docset
from clutch.docs_agent import draft as d
from clutch.seams import LocalFileSystem
from tests.unit.test_doc_review_runner import driver_for

PLAN = "# Proposal\n## Status\n## Current state\n## Target design\n## Ticket breakdown\n## Risks\n## Open decisions\nWhen?"
FS = LocalFileSystem()


@pytest.fixture
def specs(tmp_path):
    def write(name, text):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    fields = "trigger_instructions facets inputs_manifest retry_findings"
    blocks = "\n".join(f"<<clutch-data:begin {k}>>\n{{{{{k}}}}}\n<<clutch-data:end {k}>>" for k in fields.split())
    write(
        "doc/draft.md",
        f'---\nllm_surface: doc_draft\ntier: high\neffort: high\nversion: "1.0"\n---\n## Role\nDraft\n## Task\nApply\n## Inputs\n{blocks}\n## Output format\nReply\n## On-failure\nRetry',
    )
    header = 'version: "1.0"\nsummary: test\naliases: []\n'
    write("doc/triggers/create.md", f"---\ntrigger: create\n{header}applies_to: [doc_draft]\n---\nCreate")
    for key in ("type/plan", "audience/developer", "tone/default"):
        write(f"doc/facets/{key}.md", f"---\nfacet: {key}\n{header}applies_to: [create]\n---\nApply {key}")
    write("ask/doc-plan.md", "${facet}\n${files}")
    write("notes.md", "notes")
    return tmp_path


@pytest.mark.parametrize(
    "text,kind,questions,code",
    [
        (PLAN.replace("## Status", "### Status"), "plan", [], "doc_sections"),
        (PLAN.replace("## Status\n## Current state", "## Current state\n## Status"), "plan", [], "doc_sections"),
        (PLAN.replace("## Risks", "~~~md\n## Risks\n~~~"), "plan", [], "doc_sections"),
        ("# Overview\n## Scope\n```\n## Open decisions\n```", "overview", ["Why?"], "doc_open_decisions"),
        ("## Scope", "overview", [], "doc_sections"),
        ("# Title", "overview", [], "doc_sections"),
        (PLAN.replace("Current state", "CURRENT STATE!"), "plan", ["When?"], None),
    ],
)
def test_sections(text, kind, questions, code):
    # Presence-only, depth-blind and fence-blind checks accept these malformed drafts. Literal matching rejects the valid slug.
    assert [f.code for f in d.check_required_sections(text, kind, open_questions=questions)] == ([code] if code else [])


@pytest.mark.asyncio
@pytest.mark.parametrize("connect", [None, object()])
async def test_resolve_sources_omits_connect_when_none(tmp_path, connect):
    (tmp_path / "hit.md").write_text("match")
    (tmp_path / "AGENTS.md").write_text("excluded")
    hits = tuple(index.QueryHit(p, "doc", "selector", "reason", (), "", 2.5) for p in ("AGENTS.md", "missing", "hit.md", "hit.md"))
    query = AsyncMock(return_value=index.QueryResult("found", hits=hits))
    config = object()
    sources, metadata, inputs = await d.resolve_sources(["topic"], tmp_path, FS, config=config, root=tmp_path, query_fn=query, connect=connect, topic_limit=3)
    # Passing None suppresses DuckDB's default. Dropping an injected connector bypasses the fake.
    query.assert_awaited_once_with(config, tmp_path, "topic", fs=FS, exec_=None, env=None, creator=None, limit=3, **({} if connect is None else {"connect": connect}))
    # Blindly staging all hits includes conduct, missing or duplicate files. A path-only manifest loses the selector.
    expected = [dict(topic="topic", selector="selector", path="hit.md", kind="doc", purpose="reason", score=2.5)]
    assert (sources, metadata, [i.rel_path for i in inputs], inputs[0].content, json.loads(inputs[1].content)) == (
        ["hit.md"],
        expected,
        ["sources/hit.md", "sources/topic-hits.json"],
        b"match",
        expected,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["config", "root"])
async def test_resolve_sources_topic_requires_config_and_root(tmp_path, missing):
    # Checking only one prerequisite lets the other missing value reach query.
    with pytest.raises(d.DocDraftError, match="config and repository root"):
        await d.resolve_sources(["topic"], tmp_path, FS, config=None if missing == "config" else object(), root=None if missing == "root" else tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["no_index", "index_unreadable", "fulltext_unavailable", "no_match", "invalid_input", "found"])
async def test_unusable_topic(tmp_path, status):
    # Returning earlier explicit files would silently drop the failed topic.
    (tmp_path / "ok").write_text("ok")
    road = "No usable files" if status == "found" else status + (". Choose another topic" if status in ("no_match", "invalid_input") else ". Run clutch index build")
    with pytest.raises(d.DocDraftError, match=road):
        await d.resolve_sources(["ok", "topic"], tmp_path, FS, config=object(), root=tmp_path, query_fn=AsyncMock(return_value=index.QueryResult(status)))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "items,examples,road",
    [([], [], "--from"), (["*.txt"], [], "glob"), (["CLAUDE.md"], [], "Omit conduct file"), (["ok"], ["AGENTS.md"], "Omit conduct file"), (["bad"], [], "UTF-8"), (["ok"], ["missing"], "UTF-8")],
)
async def test_bad_inputs(tmp_path, items, examples, road):
    for name in ("CLAUDE.md", "AGENTS.md", "ok", "bad"):
        (tmp_path / name).write_bytes(b"\xff" if name == "bad" else b"text")
    # A permissive resolver would return partial or unsafe inputs without an actionable error.
    with pytest.raises(d.DocDraftError, match=road):
        await d.resolve_sources(items, tmp_path, FS, example_paths=examples)


@pytest.mark.asyncio
async def test_staging_collisions(tmp_path):
    cwd = tmp_path / "work"
    cwd.mkdir()
    (cwd / "note").write_text("first")
    (tmp_path / "note").write_text("second")
    # Flattening an external path onto an existing source would silently replace its contents.
    with pytest.raises(d.DocDraftError, match="distinct input names"):
        await d.resolve_sources(["note", str(tmp_path / "note")], cwd, FS)
    (cwd / "topic-hits.json").write_text("user notes")
    hit = index.QueryHit("note", "doc", "selector", "reason", (), "", 2.5)
    query = AsyncMock(return_value=index.QueryResult("found", hits=(hit,)))
    # Writing metadata over an explicit input would discard the user's file.
    with pytest.raises(d.DocDraftError, match="Rename"):
        await d.resolve_sources(["topic-hits.json", "topic"], cwd, FS, config=object(), root=cwd, query_fn=query)


@pytest.mark.asyncio
async def test_draft(specs):
    out = specs / "set"
    for name in ("z.txt", "a.txt"):
        (specs / name).write_text(name)
    script = [json.dumps(dict(markdown=text, open_questions=["When?"], summary="written")) for text in ("# Broken", PLAN)]
    driver = driver_for(specs, script)

    async def run(**options):
        return await d.draft_document(driver, out, ["notes.md", "*.txt"], specs, FS, specs_dir=specs, doc_specs_dir=specs / "doc", example_paths=[specs / "notes.md"], **options)

    for target in ("plan.md", "docset.yaml"):
        out.mkdir(exist_ok=True)
        (out / target).write_text("existing")
        # Checking only the other target or calling the model first consumes the scripted replies.
        with pytest.raises(d.DocDraftError, match="--overwrite"):
            await run()
        (out / target).unlink()
    (out / "plan.md").write_text("old")
    result = await run(overwrite=True)
    first, last = driver.llm.requests
    # A nonisolated stage, unordered expansion or missing feedback changes the actual model requests.
    assert (first.isolated, [i.rel_path for i in first.isolated_inputs], "doc_sections" in last.rendered, "doc_open_decisions" in last.rendered) == (
        True,
        ["sources/notes.md", "sources/a.txt", "sources/z.txt", "examples/notes.md"],
        True,
        True,
    )
    manifest = docset.load_docset(out / "docset.yaml")
    # Hashing the old file or publishing the rejected reply produces different bytes and slugs.
    assert ((out / "plan.md").read_text(), manifest.schema, manifest.canonical.path, manifest.canonical.sections, result.open_questions) == (
        PLAN,
        "clutch.docset/1.0",
        "plan.md",
        docset.hash_markdown_sections(PLAN),
        ["When?"],
    )


@pytest.mark.asyncio
async def test_refusals(specs):
    driver = driver_for(specs, ["{}"] * 3)
    for options, road in [({"type_tag": "bad"}, "doc facets"), ({"canonical_name": "../escape"}, "filename"), ({}, "provider"), ({"specs_dir": specs / "absent"}, "instructions")]:
        # Invalid selections and paths must fail before the provider. Exhausted retries must never publish.
        with pytest.raises(d.DocDraftError, match=road):
            await d.draft_document(driver, specs / "out", ["notes.md"], specs, FS, doc_specs_dir=specs / "doc", **({"specs_dir": specs} | options))


def test_cli(specs, monkeypatch, capsys):
    config = SimpleNamespace(state_dir=specs, providers=[SimpleNamespace(auth="FAKE_AUTH")], release=SimpleNamespace(pypi_token="TOKEN"))
    monkeypatch.setattr(cli, "load_config", lambda *a, **kw: config)
    close = AsyncMock()
    monkeypatch.setattr(cli, "build_control", lambda checkout: SimpleNamespace(providers=SimpleNamespace(close=close)))
    monkeypatch.setattr(cli, "_preflighted_llm", AsyncMock())
    monkeypatch.setattr(d.Driver, "from_config", lambda *a, **kw: object())
    result = d.DraftResult(
        docset_dir="set", canonical_path="guide.md", manifest_path="set/docset.yaml", facets={}, sections={}, open_questions=["Why?"], summary="done", sources=["topic"], topic_hits=[]
    )
    draft = AsyncMock(side_effect=[result, result, d.DocDraftError("Run clutch index build")])
    monkeypatch.setattr(d, "draft_document", draft)

    def run(*extra):
        args = "doc draft --from topic --out set --type overview --audience user --tone examples --examples x y --overwrite --canonical guide.md".split()
        rc = cli.main([*args, *extra], cwd=specs, env={"FAKE_AUTH": "secret", "PATH": "tools"})
        streams = capsys.readouterr()
        return rc, streams.out, streams.err

    # A JSON-only handler omits the readable location and question count.
    assert run() == (0, "doc draft: set/guide.md (1 open questions)\n", "")
    call = draft.await_args
    # Raw env leaks the configured key. Empty env loses PATH. Parser defaults differ from every supplied option.
    assert (call.args[1:4], [call.kwargs[k] for k in ("env", "type_tag", "audience_tag", "tone_tag", "example_paths", "canonical_name", "overwrite")]) == (
        (specs / "set", ["topic"], specs),
        [{"PATH": "tools"}, "overview", "user", "examples", [specs / "x", specs / "y"], "guide.md", True],
    )
    rc, out, _ = run("--json")
    # Plain output or a partial result cannot round-trip.
    assert (rc, json.loads(out)) == (0, result.model_dump())
    # Closing on success alone leaks the third session.
    assert (run(), close.await_count) == ((2, "", "clutch doc draft: Run clutch index build\n"), 3)


def test_files_prompt(specs, monkeypatch):
    monkeypatch.setattr(ask, "SPECS_DIR", specs)
    server = mcp.ClutchMCPServer(default_cwd=specs, last_repo_path=specs / "last", ui_state_path=specs / "ui")
    monkeypatch.setattr(server, "checkout", lambda repo: (SimpleNamespace(config=SimpleNamespace(ask_notes=None), repo=specs), None))
    # Treating every argument as required would block starting a discussion without notes.
    entry = next(p for p in server.dispatch("prompts/list", {})["prompts"] if p["name"] == "doc-plan")
    assert entry["arguments"] == [{"name": "repo", "required": False}, {"name": "files", "required": False}]
    for args, paths in [({}, "(none supplied)"), ({"files": "a.md, B/c.md"}, "- a.md\n- B/c.md"), ({"files": ["a b.md"]}, "- a b.md")]:
        msg = server.dispatch("prompts/get", {"name": "doc-plan", "arguments": args})["messages"][0]
        # Reusing stem parsing rejects paths. Splitting a supplied list loses spaces.
        assert msg["content"]["text"].endswith("Apply type/plan\n" + paths)
    # Accepting non-string list members would render integers as paths.
    with pytest.raises(mcp.InvalidParams, match="invalid files"):
        server.dispatch("prompts/get", {"name": "doc-plan", "arguments": {"files": [1]}})


@pytest.mark.parametrize("args,marker", [(["facets", "--trigger", "create", "--dimension", "tone"], "tone/examples"), (["status", "."], "notes.md")])
def test_config_free_siblings(specs, monkeypatch, capsys, args, marker):
    from clutch.docs_agent import facets

    monkeypatch.setattr(facets, "DEFAULT_DOC_SPECS_DIR", specs / "doc")
    tone = specs / "doc/facets/tone"
    (tone / "examples.md").write_text((tone / "default.md").read_text().replace("tone/default", "tone/examples"))
    (specs / "docset.yaml").write_text("schema: clutch.docset/1.0\ncanonical: {path: notes.md, facets: {type: plan}}\n")
    # Moving the whole group behind host configuration refuses both valid requests.
    rc = cli.main(["doc", *args], cwd=specs, env={})
    assert (rc, marker in capsys.readouterr().out) == (0, True)
