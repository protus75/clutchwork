# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Standalone regression script checking that observe.lock_holder reports a holder only while the flock is held, ignores a stale file with a live PID, and lets serve.start_detached spawn; prints a JSON pass, defect or error result.
# relates: [clutch/lockfile.py, clutch/observe.py, clutch/serve.py]
# owner: engine
# verified: 040a4efe
# hash: 4ba5f809445e9714b70f23178e142008d4f37c8b0fe291aaf862f89d180d483e
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from clutch import observe, serve
from clutch.lockfile import Lockfile


def main():
    scratch = Path(__file__).resolve().parents[2] / ".clutch" / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as directory:
        state = Path(directory)
        started = datetime(2026, 1, 2, tzinfo=UTC)
        lock = Lockfile(state, instance_id="regression", verb="confirm", clock=lambda: started)
        lock.acquire()
        held = observe.lock_holder(state) == started
        lock.release()
        cleared = (state / "clutch.lock").read_bytes() == b"" and observe.lock_holder(state) is None
        (state / "clutch.lock").write_text(json.dumps({"pid": os.getpid(), "started_at": started.isoformat()}))
        stale = observe.lock_holder(state) is None
        try:
            spawned = serve.start_detached(state, state, "drain", env={}, spawn=lambda *args, **kwargs: 12345)[0] == 12345
        except Exception:
            spawned = False
        return "pass" if held and cleared and stale and spawned else "defect"


try:
    outcome = main()
except Exception:
    outcome = "error"
print(json.dumps({"regression_result": outcome}))
raise SystemExit({"pass": 0, "defect": 1, "error": 2}[outcome])
