# Review: rma

Removing the diagnosis lift breaks the training export's diagnosis records in clutch/training.py, and the dashboard's artifact links in clutch/observe.py stop resolving; both files are outside the scope fence, so the ticket must widen to cover them.

## Findings

- [ticket] clutch/training.py:- The diff deletes `await lift_outbox(ctx, ticket.stem, "diagnosis", attempt=attempt, only=DIAGNOSIS_FILE)` from `stages.write_diagnosis`, so `diagnosis.json` now exists only in the worktree, which is removed after the run. `clutch/training.py:301` still reads `repo / artifact_path(stem, DIAGNOSIS_FILE)` from the main checkout. On FileNotFoundError it only counts the record as skipped, so `clutch training export --kinds diagnosis` now silently produces zero diagnosis records from real runs. That breaks the roadmap row 203 ship gate, which needs at least one record of every kind. The ticket's Out list re-sources triage, retro and stats, but not training. (do instead: Add clutch/training.py, plus a training export test, to the scope fence. Re-source diagnosis records from the journaled diagnose evidence (the latest `llm/<stem>/.../diagnose` completion result or the `diagnosis` signal) instead of the main checkout's `tickets/<stem>/diagnosis.json`.)
- [ticket] clutch/observe.py:- Removing the run-record, checks, review and diagnosis lifts (stages.implement, _check, review, write_diagnosis) means `run.md`, `checks.json`, `review.md` and `diagnosis.json` never land under `ctx.root/tickets/<stem>/`. `clutch/observe.py:1022-1025` still sets each implement, check, review and diagnose step's `path` from those main-checkout files, so every such step link now falls back to `ticket.md` or None. The snapshot that the extension and dashboard render therefore loses its artifact links. The file is outside the fence. (do instead: Add clutch/observe.py and its snapshot test to the scope fence. Either point these step paths at the journaled evidence or drop the per-surface artifact mapping, and update clutch/help.py and the docs for the step path.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "28680f7226609795225e51d0da15af0c584d3e5a",
  "stem": "retire-host-core-and-file-intake-lift-retire",
  "reviewed_sha": "28680f7226609795225e51d0da15af0c584d3e5a",
  "summary": "Removing the diagnosis lift breaks the training export's diagnosis records in clutch/training.py, and the dashboard's artifact links in clutch/observe.py stop resolving; both files are outside the scope fence, so the ticket must widen to cover them.",
  "findings": [
    {
      "code": "ticket",
      "path": "clutch/training.py",
      "line": null,
      "message": "The diff deletes `await lift_outbox(ctx, ticket.stem, \"diagnosis\", attempt=attempt, only=DIAGNOSIS_FILE)` from `stages.write_diagnosis`, so `diagnosis.json` now exists only in the worktree, which is removed after the run. `clutch/training.py:301` still reads `repo / artifact_path(stem, DIAGNOSIS_FILE)` from the main checkout. On FileNotFoundError it only counts the record as skipped, so `clutch training export --kinds diagnosis` now silently produces zero diagnosis records from real runs. That breaks the roadmap row 203 ship gate, which needs at least one record of every kind. The ticket's Out list re-sources triage, retro and stats, but not training.",
      "paved_road": "Add clutch/training.py, plus a training export test, to the scope fence. Re-source diagnosis records from the journaled diagnose evidence (the latest `llm/<stem>/.../diagnose` completion result or the `diagnosis` signal) instead of the main checkout's `tickets/<stem>/diagnosis.json`.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "clutch/observe.py",
      "line": null,
      "message": "Removing the run-record, checks, review and diagnosis lifts (stages.implement, _check, review, write_diagnosis) means `run.md`, `checks.json`, `review.md` and `diagnosis.json` never land under `ctx.root/tickets/<stem>/`. `clutch/observe.py:1022-1025` still sets each implement, check, review and diagnose step's `path` from those main-checkout files, so every such step link now falls back to `ticket.md` or None. The snapshot that the extension and dashboard render therefore loses its artifact links. The file is outside the fence.",
      "paved_road": "Add clutch/observe.py and its snapshot test to the scope fence. Either point these step paths at the journaled evidence or drop the per-surface artifact mapping, and update clutch/help.py and the docs for the step path.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "rma"
}
```
