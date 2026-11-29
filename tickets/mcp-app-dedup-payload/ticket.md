---
state: confirmed
source: human
priority: P0
kind: bug
---

## Depends on
- none

## Runs before
- bound-snapshot-status-history

## Context
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/mcp.py::ClutchMCPServer.dispatch
- clutch/ui/app.js
- tests/unit/test_mcp_app_dashboard.py

## Goal / Why
Eliminate duplicate JSON serialization in MCP responses for app-only (`visibility == ("app",)`) tools so `clutch_app_snapshot` and other dashboard-only tools do not double their wire size.

Today, `ClutchMCPServer.call_tool` returns `(value, json.dumps(value))` for app-only tools (`clutch_app_snapshot`, `clutch_app_stats`, `clutch_app_ui_state`, `clutch_app_config`, `clutch_app_ticket_confirm`, `clutch_app_ticket_reject`), and `dispatch` emits both `content[0].text` and `structuredContent`. On this repo (`tickets/mcp-app-dedup-payload/evidence/mcp-payload-evidence.txt`), a `2.19 MB` snapshot becomes `4.50 MB` on the wire, exceeding remote gRPC packet size limits and stalling local WebSocket liveness probes, even though `clutch/ui/app.js` only reads `result.structuredContent` on success.

## Boundary contract
### MCP app-only tool response envelope
- disposition: extend
- owner: clutch/mcp.py
- consumers: Antigravity MCP App dashboard (`clutch/ui/app.js`) and MCP JSON-RPC transport
- observable change: Successful `tools/call` responses for tools whose `ToolSpec.visibility == ("app",)` return a short non-empty summary string (e.g. `"ok"` or `f"{name} ok"`) in `content[0].text` instead of duplicating `json.dumps(value)`, while `structuredContent` continues to carry the full `_json(value)` payload.
- compatibility: `clutch/ui/app.js` reads `result.structuredContent` on success and only falls back to `result.content[0].text` when `result.isError` is true. Error responses (`isError: True`) and model-visible tools (`"model" in spec.visibility`) are unchanged.
- acceptance: `clutch_app_snapshot` and all other app-only tools return the full payload in `structuredContent` with `len(content[0].text) < 256` on success, while model-visible tools still serialize JSON into `content[0].text`.
- tests: `tests/unit/test_mcp_app_dedup_payload.py` and `tests/regression/mcp_app_dedup_payload.py`
- post-merge source of truth: clutch/mcp.py

## Scope in / Scope out
Scope in:
- In `clutch/mcp.py`, when `dispatch` (or `call_tool`) builds a successful `tools/call` response for any tool with `TOOLS[name].visibility == ("app",)`, emit a short non-empty text summary (under 256 characters, never `json.dumps(value)`) in `content[0].text` while preserving `structuredContent == _json(value)`.
- Add `tests/unit/test_mcp_app_dedup_payload.py` covering all app-only tools (`clutch_app_snapshot`, `clutch_app_stats`, `clutch_app_ui_state`, `clutch_app_config`, `clutch_app_ticket_confirm`, `clutch_app_ticket_reject`), verifying `structuredContent` is intact, `content[0].text` is non-empty and under 256 bytes (not a JSON dump of the payload), error responses still place the error message in `content[0].text`, and model-visible tools (`clutch_snapshot`, `clutch_stats`) still return JSON in `content[0].text`.
- Add `tests/regression/mcp_app_dedup_payload.py` implementing the `regression_result` JSON protocol against a stubbed >100 KB snapshot payload.

Scope out:
- History limits for `snapshot` and `status` (`bound-snapshot-status-history`).
- Dashboard UI history controls (`dashboard-history-controls`).
- Any changes to model-visible tool outputs or `clutch/ui/app.js`.

## Scope fence
- clutch/mcp.py
- tests/unit/test_mcp_app_dedup_payload.py
- tests/regression/mcp_app_dedup_payload.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_mcp_app_dedup_payload.py` passes and proves that for every tool in `TOOLS` with `visibility == ("app",)`, a successful `tools/call` preserves `structuredContent` and sets `content[0].text` to a non-empty string shorter than 256 characters, rather than duplicating `json.dumps(structuredContent)`.
2. `./dev.py test tests/unit/test_mcp_app_dedup_payload.py` proves that an error response (`isError: True`) from an app-only tool still includes the error message in `content[0].text`, rather than replacing it with an `"ok"` summary.
3. `./dev.py test tests/unit/test_mcp_app_dedup_payload.py` proves that model-visible tools (`clutch_snapshot`, `clutch_stats`) continue to return `json.dumps(structuredContent)` in `content[0].text`, rather than dropping their text representation.
4. `./dev.py test tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_snapshot_single_flight.py` exits 0.
5. `uv run python tests/regression/mcp_app_dedup_payload.py` prints `{"regression_result": "pass"}` and exits 0 on the fixed branch (and prints `{"regression_result": "defect"}` with non-zero exit on merge base).

## Verification
```
./dev.py test tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_snapshot_single_flight.py
```

## Definition of rejected
- Any app-only tool still serializes its full payload into `content[0].text`, or drops/alters `structuredContent`.
- Any model-visible tool loses its `content[0].text` output or any `isError` response loses its error message in `content[0].text`.
- The regression script fails to report `defect` on merge base or `pass` on the branch head.

## Time budget
- expected: 8m
- stuck: 16m

## Regression
```
uv run python tests/regression/mcp_app_dedup_payload.py
```
- carries: tests/regression/mcp_app_dedup_payload.py
