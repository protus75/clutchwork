# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Pins retirement of the commit lock: no CommitLock symbols in lockfile, no commit_lock parameter on Git, and no commit-lock help topic or snapshot field.
# relates: [clutch/git.py, clutch/help.py, clutch/lockfile.py, clutch/observe.py, clutch/status.py, tests/fakes.py, tests/git_fake.py]
# owner: engine
# verified: 2a074d51
# hash: 35c9e86f2f62c6ac2cc85e700e4a44aef67ea33b2bed826af45924430482cff6
import inspect

import pytest

from clutch import help, lockfile, observe, status
from clutch.git import Git
from tests.fakes import FakeExec
from tests.git_fake import GitFake


@pytest.mark.parametrize("symbol", ["CommitLock", "CommitLockTimeout", "COMMIT_LOCK_WAIT_S"])
def test_lockfile_retires_commit_lock_symbols(symbol):
    # A deprecated alias or a constant set to None would still be exported.
    assert not hasattr(lockfile, symbol)


def test_git_init_has_no_commit_lock_param():
    # Reject an optional parameter as well as a catch-all accepting old callers.
    assert "commit_lock" not in inspect.signature(Git.__init__).parameters
    with pytest.raises(TypeError, match="commit_lock"):
        Git(FakeExec(), env={}, timeout=1.0, commit_lock=None)


def test_help_and_snapshot_omit_commit_lock(tmp_path, monkeypatch):
    # A stale topic would still appear in the help picker.
    assert "lock.commit" not in help.TOPICS
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key} for key in help.TOPICS}, []))
    monkeypatch.setattr(observe, "journal_facts", lambda state, history: status.admission_facts(history))
    monkeypatch.setattr(observe, "load_config", lambda *args, **kwargs: None)
    monkeypatch.setattr(observe, "prompt_pick", lambda *args: {})
    ctx = observe.Context(tmp_path, tmp_path / "state", tmp_path / "config.yaml", None, GitFake(), {})
    snapshot = observe.snapshot(ctx)
    # Reject an empty lock display and a dangling header link independently.
    assert "commitLock" not in snapshot
    assert "commit" not in snapshot["headerHelp"]
