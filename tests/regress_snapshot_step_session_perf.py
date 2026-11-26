# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression script checking that observe.step_session reads only the start.json of the matching call directory among many unrelated evidence calls.
# relates: [clutch/observe.py]
# owner: clutch/observe.py
# verified: 6ee59073
# hash: 9e229b5a07cf4d9e7102bf0fb5d5e86b166e9f6579188c994eee1745b0cd1e42
import json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from clutch import observe


def main():
    evidence = Path("evidence")
    names = [quote(f"llm/other{i}/3/implement/2/1", safe="") for i in range(100)]
    names.append(quote("llm/target/3/implement/2/1", safe=""))
    entries = [evidence / "calls" / name for name in names]
    reads = []
    record = {
        "stem": "target",
        "run_seq": 3,
        "surface": "implement",
        "attempt": 2,
        "provider": {"name": "codex"},
        "native_ids": {"thread_id": "wanted"},
        "clock": {"wall_start": "2026-01-01T00:00:00+00:00"},
    }

    def read(path, *args, **kwargs):
        reads.append(path)
        return json.dumps(record)

    with patch.object(Path, "glob", return_value=iter(entries)), patch.object(Path, "read_text", read):
        result = observe.step_session(evidence, "target", "implement", 2, 3)
    passed = result == {"provider": "codex", "id": "wanted"} and reads == [entries[-1] / "start.json"]
    print(json.dumps({"regression_result": "pass" if passed else "defect"}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
