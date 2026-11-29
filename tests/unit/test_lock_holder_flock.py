# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that lock_holder follows the flock, not the PID: it reports an acquired lock, clears after release, and ignores a stale lockfile with a live PID so start_detached still spawns the drain.
# relates: [clutch/lockfile.py, clutch/observe.py, clutch/serve.py]
# owner: engine
# verified: 040a4efe
# hash: e57d07fe5e6767fd05e235fdaa382aa42b1d694958ff17083a8df5ab1f08c508
import json
import os
from datetime import UTC, datetime

from clutch import observe, serve
from clutch.lockfile import Lockfile

START = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)


def test_acquired_lock_and_release(tmp_path):
    lock = Lockfile(tmp_path, instance_id="test", verb="confirm", clock=lambda: START)
    lock.acquire()
    try:
        assert observe.lock_holder(tmp_path) == START  # Treating a same-process flock as free differs.
    finally:
        lock.release()
    assert (tmp_path / "clutch.lock").read_bytes() == b""  # Closing alone leaves the identity.
    assert observe.lock_holder(tmp_path) is None  # A live PID alone is not a holder.


def test_stale_live_pid_does_not_block_start(tmp_path):
    (tmp_path / "clutch.lock").write_text(json.dumps({"pid": os.getpid(), "started_at": START.isoformat()}))
    assert observe.lock_holder(tmp_path) is None  # A PID check incorrectly treats the file as held.
    calls = []

    def spawn(argv, **kwargs):
        calls.append((argv, kwargs))
        return 12345

    assert serve.start_detached(tmp_path, tmp_path, "drain", env={}, spawn=spawn) == (12345, tmp_path / "drain.out")
    assert len(calls) == 1 and calls[0][0][-2:] == ["engine", "drain"]  # Refusal or a wrong command differs.
