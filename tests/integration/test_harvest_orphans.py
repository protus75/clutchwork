"""Reconcile-on-entry harvest through the production run composition."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that reconcile on run entry harvests an orphaned worktree before reaping it, renders its reason again in the next prompt, and still reaps when harvest fails or the worktree is missing
# relates: [clutch/__main__.py, clutch/artifacts.py, clutch/journal.py, clutch/llm.py, clutch/runner.py, clutch/specs/__init__.py, clutch/stages.py]
# owner: engine
# verified: e6fac1ac
# hash: 5de09ac8a99a843afb3f7e5cf24561de836566300f7fea93028db973131e4c31

from pathlib import Path

import pytest

from clutch import runner
from clutch.__main__ import main
from clutch.artifacts import Harvest
from clutch.journal import EventType, Journal
from clutch.llm import FakeLLM
from clutch.specs import data_close, data_open
from clutch.stages import PRIOR_ATTEMPTS
from tests.daemon_helpers import captured_outbox  # noqa: F401
from tests.loop_helpers import author, clock, repo  # noqa: F401 -- fixture
from tests.spool_captures import write_capture
from tests.stages_helpers import ENV, STEM, agent, git, verdict

pytestmark = pytest.mark.disk_io_skip


def history(repo: Path):
    return [e for e in Journal(repo / ".clutch" / "state", clock).read() if e.ticket == STEM]


def invoke(repo: Path, script: list, stem: str = STEM) -> tuple[int, FakeLLM]:
    llm = FakeLLM(script)
    code = main(["engine", "run", stem], cwd=repo, env=ENV, clock=clock, pipeline=lambda c: runner.bind(c, llm))
    return code, llm


def orphan(repo: Path, attempt: int = 0) -> Path:
    author(repo)
    git(repo, "add", f"tickets/{STEM}/ticket.md")
    git(repo, "commit", "-m", "ticket")
    j = Journal(repo / ".clutch" / "state", clock)
    if attempt:
        j.append(EventType.STATE_TRANSITION, {"to": "running"}, ticket=STEM)
        j.append(EventType.STATE_TRANSITION, {"to": "gate_failed", "stage": "implement"}, ticket=STEM)
    j.append(EventType.STATE_TRANSITION, {"to": "running"}, ticket=STEM)
    path = repo / ".clutch" / "state" / "worktrees" / STEM
    path.parent.mkdir(parents=True, exist_ok=True)
    git(repo, "worktree", "add", "-b", STEM, str(path), "main")
    (path / "clutch" / "thing.py").write_text("orphan edit\n")
    git(path, "add", "clutch/thing.py")
    git(path, "commit", "-m", "interrupted work")
    write_capture(repo / ".clutch" / "state", STEM, attempt, "implement/error.txt", b"provider died with useful detail")
    return path


def test_run_harvests_orphan_before_reap_without_publishing_its_reason(captured_outbox, repo):
    path = orphan(repo, attempt=1)
    code, llm = invoke(repo, [agent({"clutch/thing.py": "ok\n"}), verdict()])

    assert code == 0
    harvest = Harvest.model_validate_json(captured_outbox[f"tickets/{STEM}/attempts/1/harvest.json"])
    assert harvest.attempt == 1 and harvest.terminal == "abandoned" and harvest.stage is None
    assert harvest.findings == [] and harvest.wall_seconds is None and harvest.usd is None
    assert "clutch/thing.py" in harvest.diff_stat
    assert "provider died with useful detail" in harvest.reason
    assert f"clutch({STEM}): harvest" not in git(repo, "log", "--format=%s", "main")
    events = history(repo)
    assert not any(e.key == f"ticket-plane/{STEM}/1/harvest" for e in events)
    assert not path.exists()
    implement = next(r.rendered for r in llm.requests if r.surface == "implement")
    ticket_block = implement.split(data_open("ticket"), 1)[1].split(data_close("ticket"), 1)[0]
    assert PRIOR_ATTEMPTS in ticket_block
    assert "provider died with useful detail" not in ticket_block


def test_missing_worktree_reaps_without_a_harvest_commit(repo):
    Journal(repo / ".clutch" / "state", clock).append(EventType.STATE_TRANSITION, {"to": "running"}, ticket=STEM)
    code, _ = invoke(repo, [], stem="missing")
    assert code == 2
    assert any(e.type == EventType.STATE_TRANSITION and e.body.get("to") == "abandoned" for e in history(repo))
    assert f"clutch({STEM}): harvest" not in git(repo, "log", "--format=%s", "main")


def test_harvest_failure_signals_and_still_reaps(repo, monkeypatch):
    path = orphan(repo)

    async def broken(*args, **kwargs):
        raise RuntimeError("cannot harvest")

    monkeypatch.setattr(runner, "harvest", broken)
    code, _ = invoke(repo, [], stem="missing")
    assert code == 2
    events = history(repo)
    assert [e.body for e in events if e.type == EventType.SIGNAL and e.body.get("signal") == "harvest_failed"] == [{"signal": "harvest_failed", "error": "RuntimeError: cannot harvest"}]
    assert any(e.type == EventType.STATE_TRANSITION and e.body.get("to") == "abandoned" for e in events)
    assert not path.exists()
