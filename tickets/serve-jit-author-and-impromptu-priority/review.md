# Review: snag

The diff matches the ticket's contracts closely, but `_harvest` breaks if a dispatched pipeline task raises: one failing ticket stops serve for good and leaves the other in-flight tasks without anyone waiting on them.

## Findings

- [logic] clutch/unified_serve.py:360 `_harvest` calls `task.result()` before `del self.flying[tid]` and `self.active.pop(tid)`. `pipeline.execute_fileless_ticket` can raise `PipelineError` from `merge_squash` (for example "Rebase refused", which the ticket relies on for untouched revisions, or "Forbidden merge paths") or from `_read` ("Missing ... handoff"). When it does, the exception escapes `step()`, and the failed task stays in `self.flying` and `self.active`. Every later `step()` re-raises the same exception, so `run_until_idle`/`run` stop permanently. `run(stop_event)` also exits without waiting for the other in-flight tasks, which breaks the ticket's requirement to drain all in-flight tasks cleanly. The ticket's fence also stays reserved in `occupied` forever. (do instead: In `_harvest`, remove the task from `self.flying` and `self.active` before reading its result. If the task raised, catch the exception, persist a non-merged terminal state such as `escalated` via `db.set_ticket_state`, and record a `PipelineOutcome` so the loop keeps going. Add a unit test where `merge_squash` (or a fake stage) raises and serve keeps dispatching the remaining tickets.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "fbf2314b85830495118d7072de8ce7452a0f6f12",
  "stem": "serve-jit-author-and-impromptu-priority",
  "reviewed_sha": "fbf2314b85830495118d7072de8ce7452a0f6f12",
  "summary": "The diff matches the ticket's contracts closely, but `_harvest` breaks if a dispatched pipeline task raises: one failing ticket stops serve for good and leaves the other in-flight tasks without anyone waiting on them.",
  "findings": [
    {
      "code": "logic",
      "path": "clutch/unified_serve.py",
      "line": 360,
      "message": "`_harvest` calls `task.result()` before `del self.flying[tid]` and `self.active.pop(tid)`. `pipeline.execute_fileless_ticket` can raise `PipelineError` from `merge_squash` (for example \"Rebase refused\", which the ticket relies on for untouched revisions, or \"Forbidden merge paths\") or from `_read` (\"Missing ... handoff\"). When it does, the exception escapes `step()`, and the failed task stays in `self.flying` and `self.active`. Every later `step()` re-raises the same exception, so `run_until_idle`/`run` stop permanently. `run(stop_event)` also exits without waiting for the other in-flight tasks, which breaks the ticket's requirement to drain all in-flight tasks cleanly. The ticket's fence also stays reserved in `occupied` forever.",
      "paved_road": "In `_harvest`, remove the task from `self.flying` and `self.active` before reading its result. If the task raised, catch the exception, persist a non-merged terminal state such as `escalated` via `db.set_ticket_state`, and record a `PipelineOutcome` so the loop keeps going. Add a unit test where `merge_squash` (or a fake stage) raises and serve keeps dispatching the remaining tickets.",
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
