# Review: snag

The switch, refresh, stats and error-banner changes meet the criteria, but one failure path leaves the loading banner up forever when switching to Auto and the active project is invalid.

## Findings

- [logic] clutch/ui/app.js:229 Switching the repo picker to Auto (explicitRepo = "") calls loading(), which sets `snap = undefined` and shows 'Loading active project...'. If the forced refresh then fails with `invalid_repo`, the catch condition `error.code !== "invalid_repo" || explicitRepo || snap` is false, so the error is suppressed. The loading notice is only cleared on a successful snapshot, so it stays up indefinitely and the user is never told the load failed. Before this diff, `snap` was still set at this point, so the error was shown. (do instead: On the failure path, never leave the loading notice up: when the error is suppressed and the notice still has the loading class (or when `isLoading` is true), call clearNotice() or showError(error). Keep the boot-time `invalid_repo` suppression unchanged, and add a harness assertion for an Auto switch that fails with `invalid_repo`.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "5a8e4e83c00bc73189ea03d6bae720c46fac4708",
  "stem": "mcp-dashboard-repo-switch-and-errors",
  "reviewed_sha": "5a8e4e83c00bc73189ea03d6bae720c46fac4708",
  "summary": "The switch, refresh, stats and error-banner changes meet the criteria, but one failure path leaves the loading banner up forever when switching to Auto and the active project is invalid.",
  "findings": [
    {
      "code": "logic",
      "path": "clutch/ui/app.js",
      "line": 229,
      "message": "Switching the repo picker to Auto (explicitRepo = \"\") calls loading(), which sets `snap = undefined` and shows 'Loading active project...'. If the forced refresh then fails with `invalid_repo`, the catch condition `error.code !== \"invalid_repo\" || explicitRepo || snap` is false, so the error is suppressed. The loading notice is only cleared on a successful snapshot, so it stays up indefinitely and the user is never told the load failed. Before this diff, `snap` was still set at this point, so the error was shown.",
      "paved_road": "On the failure path, never leave the loading notice up: when the error is suppressed and the notice still has the loading class (or when `isLoading` is true), call clearNotice() or showError(error). Keep the boot-time `invalid_repo` suppression unchanged, and add a harness assertion for an Auto switch that fails with `invalid_repo`.",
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
