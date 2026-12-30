# Review: snag

The lift retirement in the engine and docs matches the ticket, but one rewritten fenced test divides the captured_outbox dict by a path string, so it raises TypeError before its assertions.

## Findings

- [logic] tests/integration/test_diagnose.py:244 `test_overlong_lesson_is_trimmed_in_one_diagnosis_call` now reads `json.loads((captured_outbox / "tickets" / STEM / "diagnosis.json").read_text())`. `captured_outbox` is the dict returned by the `tests/daemon_helpers.py::captured_outbox` fixture, not a Path, so `dict / str` raises TypeError and the test can never reach its trimming assertions. (do instead: Index the captured dict as the other rewritten tests in this file do, e.g. `record = json.loads(captured_outbox[f"tickets/{STEM}/diagnosis.json"])` (or reuse the `diagnosis(captured_outbox)` helper).)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "ebccaf9a1a6bea9ad20c11683642a43330e2e6c7",
  "stem": "retire-host-core-and-file-intake-lift-retire",
  "reviewed_sha": "ebccaf9a1a6bea9ad20c11683642a43330e2e6c7",
  "summary": "The lift retirement in the engine and docs matches the ticket, but one rewritten fenced test divides the captured_outbox dict by a path string, so it raises TypeError before its assertions.",
  "findings": [
    {
      "code": "logic",
      "path": "tests/integration/test_diagnose.py",
      "line": 244,
      "message": "`test_overlong_lesson_is_trimmed_in_one_diagnosis_call` now reads `json.loads((captured_outbox / \"tickets\" / STEM / \"diagnosis.json\").read_text())`. `captured_outbox` is the dict returned by the `tests/daemon_helpers.py::captured_outbox` fixture, not a Path, so `dict / str` raises TypeError and the test can never reach its trimming assertions.",
      "paved_road": "Index the captured dict as the other rewritten tests in this file do, e.g. `record = json.loads(captured_outbox[f\"tickets/{STEM}/diagnosis.json\"])` (or reuse the `diagnosis(captured_outbox)` helper).",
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
