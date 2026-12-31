"""Declared files, provider execution and driver forwarding for isolated calls."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for isolated read-only LLM calls. They cover IsolatedInput path and hash validation, LLMRequest conflict checks, and filesystem rmtree. They also check that the claude and codex adapters run read-only in a redacted scratch directory that is cleaned up on every exit path, and that the driver forwards isolated inputs or refuses bad stages.
# relates: [clutch/git.py, clutch/llm.py, clutch/providers.py, clutch/seams.py, tests/fakes.py, tests/unit/test_driver_panel_fanout.py]
# owner: engine
# verified: 14634c7e
# hash: 37fa411098f6260fc9f95d0de80ed5292ae062d6f5eb20abc46671efdfd650fc

import asyncio
import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from clutch.git import Git
from clutch.llm import IsolatedInput, LLMRequest
from clutch.providers import CallCapture, ProviderCallError, ProviderSetupError
from clutch.seams import ExecutableNotFound, LocalFileSystem
from tests.fakes import FakeFileSystem
from tests.unit.test_driver_panel_fanout import rig as driver_rig
from tests.unit.test_evidence_envelope import KEY, SECRET, Rig, stream

PNG = b"\x89PNG\r\n\x1a\n"
HASH = "sha256:" + hashlib.sha256(PNG).hexdigest()
FILES = (IsolatedInput("doc.md", f"雪 {SECRET}".encode()), IsolatedInput("stage/page.png", PNG, "render_artifact", HASH))
REQUEST = LLMRequest("review", "inspect", "medium", "high", "ticket", None, isolated=True, isolated_inputs=FILES)


@pytest.mark.parametrize("path", [None, "", "/abs", "a/", "a//b", "a/./b", "a/../b", "a\\b", "a\0b", "CLAUDE.md", "d/AgEnTs.MD"])
def test_refuse_unsafe_path(path):
    # Normalizing before validation would admit ambiguous or reserved names.
    with pytest.raises(ValueError):
        IsolatedInput(path, b"text")


@pytest.mark.parametrize("changes", [dict(content="text", sha256=None), dict(kind="image"), dict(sha256=HASH.upper()), dict(sha256="sha256:" + "a" * 64)])
def test_bad_declaration(changes):
    # Reject malformed declarations and well-formed hashes for different bytes.
    with pytest.raises(ValueError):
        replace(FILES[1], **changes)


@pytest.mark.parametrize(
    "changes",
    [
        dict(isolated=1),
        dict(isolated=False),
        dict(worktree=Path("/repo")),
        dict(isolated_inputs=list(FILES)),
        dict(isolated_inputs=("doc",)),
        dict(isolated_inputs=(*FILES, IsolatedInput("doc.md", b"other"))),
        dict(isolated_inputs=(*FILES, IsolatedInput("stage", b"file"))),
        dict(isolated_inputs=(IsolatedInput("stage", b"file"), *FILES)),
    ],
)
def test_request_conflicts(changes):
    # Catch unchecked flags, mutable lists and order-dependent collision detection.
    with pytest.raises(ValueError):
        replace(REQUEST, **changes)


@pytest.mark.parametrize("factory", [LocalFileSystem, FakeFileSystem])
def test_rmtree(tmp_path, factory):
    fs = factory()
    root = tmp_path / "call"
    fs.write(root / "nested/doc", b"doc")
    fs.write(tmp_path / "call2/file", b"keep")
    fs.rmtree(root)
    fs.rmtree(root)
    # A shallow delete leaves descendants. String-prefix matching loses call2.
    assert (fs.entries(tmp_path), fs.entries(root), fs.entries(root / "nested"), fs.read_bytes(tmp_path / "call2/file")) == (["call2"], [], [], b"keep")


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["claude", "codex"])
@pytest.mark.parametrize("mode", ["ok", "nonzero", "timeout", "cancel", "spawn_error"])
async def test_isolated_call(tmp_path, monkeypatch, provider, mode):
    rig = Rig(tmp_path, monkeypatch)
    for name in ("CLAUDE.md", "AGENTS.md", "repo.md", "reviews/prior.md"):
        rig.fs.write(tmp_path / name, b"private")
    scratch = rig.cfg.state_dir / "doc-scratch"
    expected = {"doc.md": "雪 [REDACTED:KEY]".encode(), "stage/page.png": PNG}

    def inspect():
        argv, kwargs = rig.exec.calls[-1]
        cwd = kwargs["cwd"]
        # Catch checkout reuse, extra files, unredacted inputs or binary transcoding.
        assert cwd.parent == scratch
        assert {p.relative_to(cwd).as_posix(): p.read_bytes() for p in cwd.rglob("*") if p.is_file()} == expected
        # Reject missing read restrictions and appended write overrides.
        if provider == "claude":
            assert argv[argv.index("--tools") :][:7] == ["--tools", "Read", "Grep", "Glob", "LS", "--permission-mode", "dontAsk"]
            assert "bypassPermissions" not in argv
        else:
            assert argv[argv.index("--sandbox") :][:4] == ["--sandbox", "read-only", "-c", "approval_policy=never"]
            assert "--dangerously-bypass-approvals-and-sandbox" not in argv

    rig.exec.spawn_check = inspect
    rig.exec.out = stream(codex=provider == "codex")
    rig.exec.error = {"timeout": TimeoutError(), "cancel": asyncio.CancelledError(), "spawn_error": ExecutableNotFound(provider)}.get(mode)
    rig.exec.rc = 1 if mode == "nonzero" else 0
    capture = CallCapture(KEY, "ticket", (provider,), "first", Git(rig.exec, env={}, timeout=1), rig.clock)
    call = rig.client._adapters[provider].invoke(REQUEST, "requested", capture=capture)
    if mode == "ok":
        await call
    else:
        # Ensure each unwind actually happened, including cancellation.
        with pytest.raises(ProviderCallError if mode == "nonzero" else type(rig.exec.error)):
            await call
    # Even an unused git probe or a leftover empty call directory is a leak.
    assert [argv[0] for argv, _ in rig.exec.calls] == [provider]
    cwd = rig.exec.calls[0][1]["cwd"]
    assert (rig.fs.entries(scratch), rig.scratch()) == ([], [])
    start = rig.record("start")
    process = start.process
    # Catch ordinary repository metadata or a different recorded working directory.
    assert (process.isolated, process.conduct_file, process.writes, process.cwd, start.repo, rig.record().repo) == (True, None, False, str(cwd), None, None)
    # Compare actual staged bytes, catching hashes or lengths taken before redaction.
    assert [(i.path, i.kind, i.bytes, rig.store.get_blob(i.blob)) for i in start.isolated_inputs] == [
        ("doc.md", "input", len(expected["doc.md"]), expected["doc.md"]),
        ("stage/page.png", "render_artifact", len(PNG), PNG),
    ]


@pytest.mark.asyncio
async def test_refuse_write_before_spawn(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    # Distinguish isolation refusal from the normal missing-worktree check or late refusal.
    with pytest.raises(ProviderSetupError, match="cannot run isolated"):
        await rig.client._adapters["claude"].invoke(replace(REQUEST, surface="implement"), "model")
    assert rig.exec.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("panel", [False, True])
async def test_forward(tmp_path, panel):
    driver, stage, args, _, llm = driver_rig(['{"text":"ok"}'] * 2, tmp_path)
    stage = replace(stage, isolated=True)
    if panel:
        await driver.run_panel(stage, None, size=2, isolated_inputs=list(FILES), **args)
    else:
        await driver.run(stage, None, isolated_inputs=list(FILES), **args)
    # Catch lost flags, dropped inputs or forwarding to the first member alone.
    assert [(req.isolated, req.isolated_inputs) for req in llm.requests] == [(True, FILES)] * (2 if panel else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("panel", [False, True])
@pytest.mark.parametrize("surface, message", [("review", "requires stage.isolated"), ("implement", "cannot run isolated")])
async def test_driver_refuses_before_stage(tmp_path, panel, surface, message):
    driver, stage, args, _, llm = driver_rig([], tmp_path)
    stage = replace(stage, surface=surface, isolated=surface == "implement")
    # Reject before stage_start or any LLM request, even for a panel.
    with pytest.raises(ValueError, match=message):
        if panel:
            await driver.run_panel(stage, None, size=2, isolated_inputs=FILES, **args)
        else:
            await driver.run(stage, None, isolated_inputs=FILES, **args)
    assert (driver.log.events, llm.requests) == ([], [])


@pytest.mark.asyncio
async def test_fresh_keyless_calls(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    for _ in range(2):
        await rig.client.call(REQUEST)
    # Catch a fixed scratch path or isolation that depends on evidence capture.
    directories = {kwargs["cwd"] for _, kwargs in rig.exec.calls}
    assert (len(directories), {d.parent for d in directories}) == (2, {rig.cfg.state_dir / "doc-scratch"})
