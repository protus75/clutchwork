---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
none

## Context
- clutch/status.py::project
- clutch/observe.py::snapshot
- vscode-clutchwork/media/view.js
- vscode-clutchwork/media/view.css
- tests/unit/test_status_verdict_decisions.py
- tests/integration/test_status.py
- tests/ui_shared_renderers.js
- tests/integration/test_ui_shared_renderers.py

## Goal / Why
Make `verdictDecisions` rows in the Tickets view readable and stop stale stemless engine control decisions (such as `kill`) from lingering forever. Today, `vscode-clutchwork/media/view.js` dumps each decision in muted `.status` text as `${d.request_id}: ${d.verb} ${d.stem}: ${d.decision} -- ${d.reason}`, which displays an unreadable 32-char hex request ID, a dangling space (`kill :`) when `stem` is empty, and low-contrast truncated text; meanwhile `clutch/status.py::project` retires ticket-scoped decisions on later verdicts but never retires stemless engine control decisions even after a later accepted decision for the same verb.

## Boundary contract
### Snapshot verdictDecisions display field
- disposition: extend
- owner: clutch/observe.py
- consumers: `vscode-clutchwork/media/view.js` (shared by VS Code extension and Antigravity MCP dashboard) and `tests/integration/test_status.py`
- observable change: each dict in `snap["verdictDecisions"]` adds a pre-formatted `display` string (`<target>: <decision> -- <reason>` where `<target>` is `" ".join(p for p in (verb, stem) if p) or "control request"`), moving the raw `request_id` out of the main line into the hover tooltip while keeping existing `request_id`, `verb`, `stem`, `decision`, and `reason` keys intact
- compatibility: existing keys on `verdictDecisions` items are preserved; `tests/integration/test_status.py` updates its exact-equality assertion to include `display`
- acceptance: unit tests prove `display` omits empty `stem`/`verb` gaps and raw `request_id`, and `view.js` renders `d.display` in a styled `.decision-row` with `request_id` in `title`
- tests: `tests/unit/test_verdict_decisions_display.py`, `tests/integration/test_status.py`, `tests/ui_shared_renderers.js`, and `tests/integration/test_ui_shared_renderers.py`
- post-merge source of truth: clutch/observe.py

### Stemless control decision retirement
- disposition: extend
- owner: clutch/status.py
- consumers: `clutch view status`, `clutch/observe.py::snapshot`
- observable change: in `clutch/status.py::project`, a stemless `control_decision` (`stem` is `None` or `""`) with a non-empty `verb` is retired when a later `control_decision` in the journal has `decision == "accepted"` for that same `verb` (and empty/`None` stem)
- compatibility: ticket-scoped retirement (`draft_confirmed` / `reject_verdict`) and stemless rejections with `verb` empty or without a later accepted decision for that verb are unchanged; all tests in `tests/unit/test_status_verdict_decisions.py` stay passing unchanged
- acceptance: unit tests prove a later accepted stemless `control_decision` for `kill` retires earlier stale/rejected `kill` decisions, while an earlier accepted `kill` or a later accepted decision for a different verb (`stop`) does not retire it
- tests: `tests/unit/test_verdict_decisions_display.py` and `tests/unit/test_status_verdict_decisions.py`
- post-merge source of truth: clutch/status.py

## Scope in / Scope out
In scope:
- In `clutch/status.py::project`:
  - Track `resolved_verbs` (non-empty `verb` values seen on later stemless `control_decision` signals with `decision == "accepted"` while scanning `reversed(events)`).
  - Skip an earlier stemless `control_decision` (`not e.body.get("stem")`) when `e.body.get("verb")` is in `resolved_verbs`.
- In `clutch/observe.py`:
  - Add a pure helper `_format_verdict_decision(verb, stem, decision, reason) -> str` returning `f"{target}: {decision} -- {reason}"` where `target = " ".join(p for p in (verb, stem) if p) or "control request"`.
  - Include `"display": _format_verdict_decision(verb, stem, decision, reason)` on each dict emitted in `snap["verdictDecisions"]`.
- In `vscode-clutchwork/media/view.js`:
  - Render each item of `snap.verdictDecisions` as `<div class="decision-row">` with `textContent = d.display` (no JS string-trimming or formatting logic) and `title = [d.request_id, snap.help[snap.verdictDecisionsHelp].text].filter(Boolean).join('\n')`.
- In `vscode-clutchwork/media/view.css`:
  - Add `.decision-row` styling using `color: inherit;` (inheriting `body`'s primary foreground without repeating any `--vscode-*` fallback string counted by `test_css_fallbacks`), `border-left: 3px solid var(--clutch-blocked);`, `background: rgba(234, 92, 0, 0.12);`, `padding: 4px 8px;`, `margin: 4px 4px 6px;`, and `white-space: normal;` so decision notices wrap cleanly and stand out from ticket rows.
- Update `tests/integration/test_status.py` line 295 to include `"display": "confirm draft: stale -- hold changed"` in the expected `snap["verdictDecisions"]` dict.
- Add `tests/unit/test_verdict_decisions_display.py` (new unit test file) covering `_format_verdict_decision` (ticket verb+stem, stemless verb like `kill`, empty verb+stem), `snapshot()["verdictDecisions"]` including `display`, and stemless `control_decision` retirement in `status.project` (later accepted same verb retires; earlier accepted or different verb does not).
- Update `tests/ui_shared_renderers.js` (invoked by `tests/integration/test_ui_shared_renderers.py`) to test rendering a non-empty `verdictDecisions` entry in `createTicketsView`, asserting `.decision-row` renders `d.display` (without raw `request_id` in textContent), puts `d.request_id` and help text in `title`, and asserting `vscode-clutchwork/media/view.css` declares `.decision-row` with `white-space: normal`.

Out of scope:
- Changing `clutch/status.py::render` CLI text format (preserve existing assertions in `tests/unit/test_status_verdict_decisions.py`).
- Changing `clutch/ui/app.js` or `clutch/ui/dashboard.css`.
- Adding a dismiss button or mutating the journal from the UI.

## Scope fence
- clutch/status.py
- clutch/observe.py
- vscode-clutchwork/media/view.js
- vscode-clutchwork/media/view.css
- tests/unit/test_verdict_decisions_display.py
- tests/integration/test_status.py
- tests/ui_shared_renderers.js

## Acceptance criteria
1. `./dev.py test tests/unit/test_verdict_decisions_display.py` proves `_format_verdict_decision("kill", "", "stale", "read the current lifecycle")` returns `"kill: stale -- read the current lifecycle"` (ruling out a dangling `"kill :"` space or raw hex request ID), `_format_verdict_decision("confirm", "draft", "stale", "hold changed")` returns `"confirm draft: stale -- hold changed"`, and `_format_verdict_decision("", "", "rejected", "bad shape")` returns `"control request: rejected -- bad shape"`.
2. `./dev.py test tests/unit/test_verdict_decisions_display.py` proves `status.project` retires an earlier stemless `control_decision` (`verb="kill"`, `decision="stale"`) when a later stemless `control_decision` has `verb="kill"`, `decision="accepted"` (returning `()` instead of keeping the stale `kill`), while an earlier accepted `kill` or a later accepted `stop` does not retire it.
3. `./dev.py test tests/unit/test_status_verdict_decisions.py` passes unchanged.
4. `./dev.py test tests/integration/test_status.py` passes with `snap["verdictDecisions"][0]["display"] == "confirm draft: stale -- hold changed"`.
5. `./dev.py test tests/integration/test_ui_shared_renderers.py` passes `tests/ui_shared_renderers.js`, proving `createTicketsView` renders a `verdictDecisions` entry as a `.decision-row` node whose `textContent` equals `d.display` (not containing `d.request_id`), whose `title` contains both `d.request_id` and the verdict-decisions help text, and that `vscode-clutchwork/media/view.css` defines `.decision-row` with `white-space: normal` (ruling out muted single-line `.status` truncation).

## Verification
```
./dev.py test tests/unit/test_verdict_decisions_display.py tests/unit/test_status_verdict_decisions.py tests/integration/test_status.py tests/integration/test_ui_shared_renderers.py
```

## Definition of rejected
- Any JS formatting or string-trimming logic in `vscode-clutchwork/media/view.js` that duplicates Python formatting instead of rendering `d.display`.
- Any change to `clutch/status.py::render` that breaks `tests/unit/test_status_verdict_decisions.py`.
- Any edit to files outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m
