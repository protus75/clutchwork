# Review: snag

The limits work as the ticket asks across config, snapshot, status, the CLI and MCP, but `observe.snapshot` now reads the whole engine log on every call whatever the step limit, the unused `STEPS` constant was left behind, and the `view status` help was not updated for the new `--resolved-box-limit` flag.

## Findings

- [acceptance] clutch/observe.py:790 `snapshot` now always calls `read_lines(engine_log_path(state), None)`, so every snapshot reads the whole engine log, even at the default `steps_limit=20`. The extension and dashboard poll this snapshot often. The ticket says to drop the 4000-line cap only when `steps_limit is None` or `> 4000`. The full log also feeds `current_step` at line 896, so this changes more than the steps list. (do instead: Keep the 4000-line read for small limits and read the full log only when `steps_limit is None or steps_limit > 4000`, for example `read_lines(path, None if steps_limit is None or steps_limit > 4000 else 4000)`.)
- [logic] clutch/observe.py:1019 Calling `recent_steps(state, log, None)` instead of `recent_steps(state, log, STEPS)` leaves `STEPS = 40` in `clutch/observe.py` unused, a leftover the minimal-change rule forbids. (do instead: Delete the now-unused `STEPS` constant in the same change.)
- [acceptance] clutch/__main__.py:382 `view status` gains `--resolved-box-limit`, but its `_command` help still says `--short omits resolved Suggestion Box history...`, does not mention the new default of 20 resolved rows or `all`, and its examples are still `["clutch view status", "clutch view status --short"]`. Scope in asks to update the `_command` descriptions and examples for both commands, and the Command help rule requires it. (do instead: Update the `view status` `does=` text to describe the default cap of 20 resolved rows and `--resolved-box-limit <N|all>`, and add an example such as `clutch view status --resolved-box-limit all`.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "55cef27dbc69ca8d434a2133895f0acd047139ee",
  "stem": "bound-snapshot-status-history",
  "reviewed_sha": "55cef27dbc69ca8d434a2133895f0acd047139ee",
  "summary": "The limits work as the ticket asks across config, snapshot, status, the CLI and MCP, but `observe.snapshot` now reads the whole engine log on every call whatever the step limit, the unused `STEPS` constant was left behind, and the `view status` help was not updated for the new `--resolved-box-limit` flag.",
  "findings": [
    {
      "code": "acceptance",
      "path": "clutch/observe.py",
      "line": 790,
      "message": "`snapshot` now always calls `read_lines(engine_log_path(state), None)`, so every snapshot reads the whole engine log, even at the default `steps_limit=20`. The extension and dashboard poll this snapshot often. The ticket says to drop the 4000-line cap only when `steps_limit is None` or `> 4000`. The full log also feeds `current_step` at line 896, so this changes more than the steps list.",
      "paved_road": "Keep the 4000-line read for small limits and read the full log only when `steps_limit is None or steps_limit > 4000`, for example `read_lines(path, None if steps_limit is None or steps_limit > 4000 else 4000)`.",
      "kind": null,
      "unit": null
    },
    {
      "code": "logic",
      "path": "clutch/observe.py",
      "line": 1019,
      "message": "Calling `recent_steps(state, log, None)` instead of `recent_steps(state, log, STEPS)` leaves `STEPS = 40` in `clutch/observe.py` unused, a leftover the minimal-change rule forbids.",
      "paved_road": "Delete the now-unused `STEPS` constant in the same change.",
      "kind": null,
      "unit": null
    },
    {
      "code": "acceptance",
      "path": "clutch/__main__.py",
      "line": 382,
      "message": "`view status` gains `--resolved-box-limit`, but its `_command` help still says `--short omits resolved Suggestion Box history...`, does not mention the new default of 20 resolved rows or `all`, and its examples are still `[\"clutch view status\", \"clutch view status --short\"]`. Scope in asks to update the `_command` descriptions and examples for both commands, and the Command help rule requires it.",
      "paved_road": "Update the `view status` `does=` text to describe the default cap of 20 resolved rows and `--resolved-box-limit <N|all>`, and add an example such as `clutch view status --resolved-box-limit all`.",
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
