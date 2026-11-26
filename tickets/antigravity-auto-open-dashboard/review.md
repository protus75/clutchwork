# Review: rma

The code, root rules/AGENTS.md, host-contract.md and the tests meet every acceptance criterion, but README.md's Antigravity plugin file list is now out of date and fixing it means editing README.md, which is outside the scope fence.

## Findings

- [ticket] README.md:- README.md line 128 still lists the plugin bundle's files without the new one: "The ClutchWork Antigravity plugin is a thin wrapper (`plugin.json`, `mcp_config.json`, `hooks.json`, `assets/logo.png`, and `skills/clutch-*/SKILL.md`)". The diff adds `rules/AGENTS.md` to `portable_bundle_files` and `install_plugin` and commits it at the repo root, so this list no longer matches the bundle. README.md is not in `## Scope fence`, so the fix can't be made inside this ticket. (do instead: Add README.md to `## Scope fence` and Scope in, and require that line 128's file list include `rules/AGENTS.md` (for example, 'and `rules/AGENTS.md`, which opens the dashboard on the tickets tab after an interactive chat drafts a ticket'). Then re-run Implement.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "5830c2f63911c4d32c904558a7d3c9816116ae4e",
  "stem": "antigravity-auto-open-dashboard",
  "reviewed_sha": "5830c2f63911c4d32c904558a7d3c9816116ae4e",
  "summary": "The code, root rules/AGENTS.md, host-contract.md and the tests meet every acceptance criterion, but README.md's Antigravity plugin file list is now out of date and fixing it means editing README.md, which is outside the scope fence.",
  "findings": [
    {
      "code": "ticket",
      "path": "README.md",
      "line": null,
      "message": "README.md line 128 still lists the plugin bundle's files without the new one: \"The ClutchWork Antigravity plugin is a thin wrapper (`plugin.json`, `mcp_config.json`, `hooks.json`, `assets/logo.png`, and `skills/clutch-*/SKILL.md`)\". The diff adds `rules/AGENTS.md` to `portable_bundle_files` and `install_plugin` and commits it at the repo root, so this list no longer matches the bundle. README.md is not in `## Scope fence`, so the fix can't be made inside this ticket.",
      "paved_road": "Add README.md to `## Scope fence` and Scope in, and require that line 128's file list include `rules/AGENTS.md` (for example, 'and `rules/AGENTS.md`, which opens the dashboard on the tickets tab after an interactive chat drafts a ticket'). Then re-run Implement.",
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
