# Review: snag

The fix in clutch/mcp.py is correct and meets the ticket, but the unwritable-path unit test writes a temp file outside tmp_path.

## Findings

- [logic] tests/unit/test_mcp_atomic_state_writes.py:75 test_unwritable_state_paths sets `server.last_repo_path = tmp_path` and `server.ui_state_path = tmp_path`. `LocalFileSystem.write` (clutch/seams.py:350-357) puts its temp file at `path.with_name(f".{path.name}.tmp")` and writes it before `os.replace` fails, so the test creates `.<tmp_path name>.tmp` in pytest's shared base directory, outside tmp_path. A unit test must not write to disk outside tmp_path, and this stray file stays behind after the test. (do instead: Point both state paths at a directory inside tmp_path, for example `blocked = tmp_path / "blocked"; blocked.mkdir(); server.last_repo_path = blocked; server.ui_state_path = blocked`, so the temp file the write leaves behind stays inside tmp_path.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "7780312471e4ed13e030776ecae40dc44ce6b200",
  "stem": "mcp-atomic-state-writes",
  "reviewed_sha": "7780312471e4ed13e030776ecae40dc44ce6b200",
  "summary": "The fix in clutch/mcp.py is correct and meets the ticket, but the unwritable-path unit test writes a temp file outside tmp_path.",
  "findings": [
    {
      "code": "logic",
      "path": "tests/unit/test_mcp_atomic_state_writes.py",
      "line": 75,
      "message": "test_unwritable_state_paths sets `server.last_repo_path = tmp_path` and `server.ui_state_path = tmp_path`. `LocalFileSystem.write` (clutch/seams.py:350-357) puts its temp file at `path.with_name(f\".{path.name}.tmp\")` and writes it before `os.replace` fails, so the test creates `.<tmp_path name>.tmp` in pytest's shared base directory, outside tmp_path. A unit test must not write to disk outside tmp_path, and this stray file stays behind after the test.",
      "paved_road": "Point both state paths at a directory inside tmp_path, for example `blocked = tmp_path / \"blocked\"; blocked.mkdir(); server.last_repo_path = blocked; server.ui_state_path = blocked`, so the temp file the write leaves behind stays inside tmp_path.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "snag"
}
```
