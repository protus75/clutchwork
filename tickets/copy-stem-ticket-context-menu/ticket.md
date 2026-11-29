---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
none

## Context
- clutch/observe.py::MENU
- clutch/observe.py::row_menu
- clutch/ui/app.js
- vscode-clutchwork/package.json
- vscode-clutchwork/extension.js
- tests/unit/test_menu_copy_stem.py
- tests/mcp_app_dashboard.js

## Goal / Why
Right-clicking any ticket row in either the VS Code extension or the Antigravity MCP App dashboard offers **Copy Stem** and copies that ticket's stem to the clipboard. Currently `clutchCopyStem` in `clutch/observe.py` is admitted only for rows in the `merged` section (so VS Code hides **Copy Stem** on queued, running, and blocked tickets), and the Antigravity dashboard (`clutch/ui/app.js`) omits **Copy Stem** from its ticket context menu altogether, forcing the operator to type stems manually.

## Boundary contract

### Snapshot ticket menu (`clutchCopyStem`)
- disposition: extend
- owner: clutch/observe.py
- consumers: VS Code extension (`vscode-clutchwork/package.json` `webview/context` + `vscode-clutchwork/extension.js` `clutch.ticket.copyStem`), Antigravity dashboard (`clutch/ui/app.js` `ticketContext`), and `row["next"]` in `clutch/observe.py::snapshot`
- observable change: `MENU["clutchCopyStem"]` admits every ticket row regardless of section (`merged`, `queued`, `running`, `blocked`) instead of only `section == "merged"`, so `row["menu"]["clutchCopyStem"]` is `"on"` for all ticket rows (and `clutch.ticket.copyStem` / `command.clutch.ticket.copyStem` appears in `row["next"]`)
- compatibility: additive for consumers; `clutchCopyStem` remains an `extension_only=True` entry with command `clutch.ticket.copyStem` and visibility `"on"`
- acceptance: `observe.MENU["clutchCopyStem"]` returns `"admit"` and `observe.row_menu` emits `"clutchCopyStem": "on"` for `merged`, `queued`, `running`, and `blocked` sections
- tests: `tests/unit/test_menu_copy_stem.py` and `tests/integration/test_menu_verb_parity.py`
- post-merge source of truth: `clutch/observe.py`

### Antigravity dashboard ticket context menu
- disposition: extend
- owner: clutch/ui/app.js (bundled into `clutch/ui/dashboard.html`)
- consumers: Antigravity MCP App dashboard users (`ui://clutch/dashboard.html`)
- observable change: when `row.menu.clutchCopyStem === "on"`, the ticket right-click context menu renders a `Copy Stem` item in group 0 (after `Open ticket.md`) that writes `row.stem` to the clipboard via `navigator.clipboard.writeText`, falling back to a temporary `<textarea>` + `document.execCommand("copy")` when `navigator.clipboard.writeText` is unavailable or rejects, and surfacing an error notice via `showError` if copying still fails; when `row.menu.clutchCopyStem !== "on"`, `Copy Stem` is omitted
- compatibility: existing context menu groups, separator count (3 separators across 4 groups), and actions are unchanged; `clutch/ui/dashboard.html` is rebuilt via `./dev.py ui-bundle`
- acceptance: right-clicking a ticket row with `clutchCopyStem: "on"` shows `Copy Stem` in the menu and clicking it copies `row.stem` (testing primary Clipboard API, `execCommand("copy")` fallback, failure notice, and omission when `clutchCopyStem` is `"off"`)
- tests: `tests/mcp_app_dashboard.js` run by `tests/integration/test_mcp_app_dashboard.py`
- post-merge source of truth: `clutch/ui/app.js` and `clutch/ui/dashboard.html`

## Scope in / Scope out
In scope:
- Update `MENU["clutchCopyStem"]` in `clutch/observe.py` to admit every ticket row regardless of section (still `extension_only=True`, `command="clutch.ticket.copyStem"`). Note that `vscode-clutchwork/package.json` (`when: "webviewId == 'clutch.tickets' && clutchCopyStem == 'on'"`, `group: "1_open@2"`), `vscode-clutchwork/extension.js` (`clutch.ticket.copyStem`), `vscode-clutchwork/media/view.js`, and `clutch/help.py` already wire this command for any row whose `menu.clutchCopyStem == "on"`, so no edits under `vscode-clutchwork/` or `clutch/help.py` are needed.
- Update `tests/unit/test_menu_copy_stem.py` to assert that `clutchCopyStem` is admitted and `"on"` across all four sections (`merged`, `queued`, `running`, `blocked`).
- Add a `Copy Stem` item to `ticketContext` in `clutch/ui/app.js` inside `groups[0]` (right after `Open ticket.md`), gated on `row.menu.clutchCopyStem === "on"`, that copies `row.stem` using `navigator.clipboard.writeText` with a `document.execCommand("copy")` fallback (using a temporary `<textarea>` appended to `document.body`, selected, copied, and removed in `finally`) and surfaces an error via `showError` if neither mechanism succeeds.
- Rebuild `clutch/ui/dashboard.html` with `./dev.py ui-bundle` so the committed MCP App bundle includes the updated `clutch/ui/app.js`.
- Extend `tests/mcp_app_dashboard.js` to set `clutchCopyStem: 'on'` on the fixture row and verify: (a) `Copy Stem` appears in the ticket context menu when `clutchCopyStem === 'on'` and is omitted when `'off'`; (b) clicking `Copy Stem` calls `navigator.clipboard.writeText('alpha')`; (c) when `navigator.clipboard.writeText` rejects or is absent, it falls back to `document.execCommand('copy')` with a textarea containing `'alpha'` and removes the textarea; (d) when both fail, the error notice is shown.

Out of scope:
- Editing `vscode-clutchwork/` files (already wired to `clutchCopyStem == 'on'`).
- Adding copy-session or other new context menu actions to `clutch/ui/app.js`.
- Changing `clutch/mcp.py` resource `_meta` or `clutch/help.py` copy text (already says `"Copy the selected ticket's stem."`).

## Scope fence
- clutch/observe.py
- clutch/ui/app.js
- clutch/ui/dashboard.html
- tests/unit/test_menu_copy_stem.py
- tests/mcp_app_dashboard.js

## Acceptance criteria
1. `observe.MENU["clutchCopyStem"]` returns `"admit"` and `observe.row_menu` returns `"clutchCopyStem": "on"` (not `"off"`) for `merged`, `queued`, `running`, and `blocked` sections, verified by `./dev.py test tests/unit/test_menu_copy_stem.py`.
2. Snapshot menu verb parity still holds with `clutchCopyStem` in the `extension_only` set and `row["next"]` matching `help`, verified by `./dev.py test tests/integration/test_menu_verb_parity.py`.
3. In the Antigravity dashboard (`clutch/ui/app.js`), right-clicking a ticket row with `row.menu.clutchCopyStem === "on"` renders `Copy Stem` in group 0 (keeping 3 `.menu-sep` separators) and clicking it copies `row.stem` via `navigator.clipboard.writeText`, falls back to `document.execCommand("copy")` when Clipboard API is unavailable or rejects, shows an error notice if both fail, and omits `Copy Stem` when `row.menu.clutchCopyStem === "off"`, verified by `./dev.py test tests/integration/test_mcp_app_dashboard.py`.
4. The committed `clutch/ui/dashboard.html` is rebuilt via `./dev.py ui-bundle` and matches the freshly bundled output (no stale bundle left on disk), verified by `./dev.py test tests/integration/test_mcp_dashboard_wheel.py`.

## Verification
```
./dev.py test tests/unit/test_menu_copy_stem.py tests/integration/test_menu_verb_parity.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_dashboard_wheel.py
```

## Definition of rejected
- `clutchCopyStem` remains restricted to `merged` rows or stops being `extension_only=True`.
- `clutch/ui/app.js` shows `Copy Stem` unconditionally instead of checking `row.menu.clutchCopyStem === "on"`, or fails silently without fallback when `navigator.clipboard.writeText` is blocked by an iframe Permissions Policy.
- `clutch/ui/dashboard.html` is not rebuilt to match `clutch/ui/app.js`.
- Any file outside `## Scope fence` is modified.

## Time budget
- expected: 8m
- stuck: 16m
