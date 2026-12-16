---
state: confirmed
source: human
priority: P1
kind: bug
---

## Depends on
none

## Context
- clutch/ui/app.js
- tests/mcp_app_dashboard.js
- tests/mcp_app_dashboard_switch_errors.js
- tests/integration/test_mcp_app_dashboard.py
- tests/regress_mcp_dashboard_switch_errors.py
- dev.py::build_ui_bundle

## Goal / Why
Make the Antigravity ClutchWork MCP App dashboard (`clutch/ui/app.js`) recover automatically from transient upstream proxy/transport errors (such as gRPC code `14` / `[unavailable] Upstream proxy error: HTTP 503: Rpc failed due to xhr error` on Antigravity's `ProxyCommand?$unique=CallMcpAppTool`, observed on mobile Chrome remote sessions) and reduce unnecessary background `ProxyCommand` RPCs:
1. Today, when a background poll (`refresh({ poll: true })`) or any `app.callServerTool` call hits a transient proxy/transport rejection, `showError` pins a `⚠ 14` alert banner at the top of the dashboard and subsequent successful background polls never clear it (`refresh` only calls `clearNotice()` when `!poll && !isLoading`).
2. Today, if the initial `clutch_app_ui_state` `get` call during `createDashboardApp()` rejects with a proxy 503, startup throws an unhandled rejection before `schedule()`, `window.addEventListener("focus", ...)`, or `refresh({ force: true })` runs, leaving the dashboard permanently blank with no retry.
3. Today, every passive 15-second poll and `window.focus` refresh calls `clutch_app_config` (`action: "get"`) even when the active repository root has not changed, adding a third redundant `ProxyCommand` RPC on every background tick.

## Boundary contract
### MCP dashboard client transient recovery and polling
- disposition: extend
- owner: clutch/ui/app.js
- consumers: Antigravity MCP App dashboard (`ui://clutch/dashboard.html`) built by `dev.py::build_ui_bundle`
- observable change: transient transport/proxy rejections from `app.callServerTool` and passive-poll errors are cleared automatically when a later `refresh()` succeeds while explicit domain tool errors (`result.isError === true` on user-initiated actions) continue to persist across passive polls until dismissed or superseded by an explicit refresh/repo switch; a `clutch_app_ui_state` failure during startup no longer aborts `createDashboardApp()`, keeps `hydrated` false until hydration succeeds so defaults never overwrite saved state, still registers the refresh interval and `focus` listener, and retries hydration on a later successful refresh; passive `poll: true` refreshes skip `clutch_app_config` (`action: "get"`) when config was already loaded for the current `snap.root`
- compatibility: all MCP tool names, schemas, `ui_state` persistence keys, manual Refresh / repo-switch behavior, and explicit domain error persistence (`tests/mcp_app_dashboard_switch_errors.js`) remain unchanged
- acceptance: Node harness tests against the built bundle prove auto-clearing of transient proxy and passive-poll errors on subsequent successful polls while preserving explicit domain error banners across passive polls, surviving startup `clutch_app_ui_state` failures with scheduled recovery and deferred hydration, and omitting `clutch_app_config` on unchanged-root passive polls while still fetching it on boot, manual Refresh, repo switch, and config save
- tests: `tests/mcp_app_dashboard_proxy_recovery.js`, `tests/integration/test_mcp_app_dashboard.py`, existing `tests/mcp_app_dashboard.js` and `tests/mcp_app_dashboard_switch_errors.js`, and carried reproducer `tests/regress_mcp_dashboard_proxy_recovery.py`
- post-merge source of truth: clutch/ui/app.js

## Scope in / Scope out
In scope:
- In `clutch/ui/app.js`:
  - In `callTool()`, tag errors constructed from `result.isError` with `error.toolError = true` so server-side domain refusals are distinguishable from thrown transport/proxy rejections (`app.callServerTool` rejecting directly, e.g., `{ code: 14, message: "[unavailable] Upstream proxy error: HTTP 503..." }`).
  - Track a boolean `noticeTransient` (reset to `false` inside `clearNotice()`). Extend `showError(error, { transient = false } = {})` so `noticeTransient` is set to `true` when `transient` is true or when `error` is a non-null object without `error.toolError` (a transport/proxy rejection), and `false` for explicit string notices or explicit `result.isError` domain errors.
  - In `refresh({ poll = false, force = false, loading: isLoading = false } = {})`:
    - When `clutch_app_snapshot` and `clutch_engine_control` succeed (and `generation === refreshGen`), clear the notice if `notice.className === "notice notice-loading" || noticeTransient` (leaving explicit non-transient error notices intact on passive polls).
    - In the `catch` block, pass `{ transient: poll }` to `showError(error, { transient: poll })`.
  - Extract startup UI-state hydration into an async helper `hydrateUiState()` that calls `clutch_app_ui_state` (`action: "get"`), applies the saved layout/settings fields, and sets `hydrated = true`.
    - During `createDashboardApp()` boot, wrap `await hydrateUiState()` in `try / catch`: on failure, call `showError(error, { transient: true })`, leave `hydrated = false` (so `persist()` cannot overwrite saved `dashboard-state.json` with defaults), still sync default input values (`refreshInput`, `statsInput`, `playInput`), call `schedule()`, register the `window` `focus` listener, and run `await refresh({ force: true })` so the dashboard resolves cleanly and keeps polling to recover.
    - Inside `refresh()`, right after `clutch_app_snapshot` and `clutch_engine_control` succeed for the current generation (`generation === refreshGen`) and **before** the `if (!boxInitialized)` check and DOM rendering, if `!hydrated`, call `await hydrateUiState()` inside a `try / catch` (and re-run `schedule()` if `refreshSeconds` changed) so saved `order`, `open`, `heights`, `boxInitialized`, and `recentRepos` apply before `boxInitialized` is evaluated and without breaking the rendered snapshot if hydration fails again.
  - Track `configRoot` (initially `null`, assigned `configRoot = snap.root` **only** after `clutch_app_config` `action: "get"` succeeds and `generation === refreshGen`, so a failed config fetch leaves `configRoot` unchanged and is retried on the next poll). Inside `refresh()`, fetch `clutch_app_config` (`action: "get"`) only when `!poll || changedRoot || configRoot !== snap.root`, skipping redundant config fetches on passive `poll: true` ticks once config has succeeded for the current `snap.root`.
- Add `tests/mcp_app_dashboard_proxy_recovery.js` accepting `process.argv[2]` as the built `dashboard.html` bundle path and using only the existing `ClutchDashboardApp.createDashboardApp({ app, root })` API (no new app hooks, so it runs cleanly against the merge-base bundle and fails there on assertions rather than missing symbols), testing:
  1. A thrown proxy error (`Object.assign(new Error("[unavailable] Upstream proxy error: HTTP 503..."), { code: 14 })`) during a passive poll displays the `⚠ 14` alert banner, and the next successful passive poll automatically clears/hides `.notice`.
  2. A thrown proxy error during a manual Refresh also displays the `⚠ 14` alert banner and clears automatically on the next successful passive poll, whereas a server domain error (`result.isError: true`, `code: "bad_repo"`) during manual Refresh still persists across a subsequent successful passive poll.
  3. When `clutch_app_ui_state` (`action: "get"`) rejects with a proxy 503 during `createDashboardApp()` boot (even if the initial snapshot also rejects with 503), `createDashboardApp()` resolves without throwing, registers the poll interval and `focus` listener, does not issue `clutch_app_ui_state` `action: "set"` while unhydrated, displays the error banner, and on a later successful poll clears the banner, renders tickets, retries `clutch_app_ui_state` `action: "get"`, and applies the saved section `order` and `open` state (including saved `box` open state) to the DOM.
  4. Passive `poll: true` ticks (both timer interval and `window.focus`) when `snap.root` is unchanged and config already loaded do not invoke `clutch_app_config` (`action: "get"`), whereas initial boot, manual Refresh, repo switch (changing `snap.root`), and Save `config.yaml` do invoke `clutch_app_config` (`action: "get"`); furthermore, if a `clutch_app_config` fetch fails with a proxy 503, `configRoot` is not marked loaded so the next passive poll retries `clutch_app_config`, populates Settings inputs, and clears the transient error banner before subsequent passive polls skip it again.
- Update `tests/integration/test_mcp_app_dashboard.py` to run `subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_proxy_recovery.js"), str(out)], check=True, timeout=20)` alongside the existing node harness scripts.
- Add `tests/regress_mcp_dashboard_proxy_recovery.py` following `tests/regress_mcp_dashboard_switch_errors.py`: it builds the UI bundle with `dev.build_ui_bundle`, runs `node tests/mcp_app_dashboard_proxy_recovery.js <bundle>`, sends diagnostics to stderr, and prints exactly one JSON object to stdout (`{"regression_result": "pass"}` with exit 0 on node exit 0, `{"regression_result": "defect"}` with exit 1 on node non-zero exit, or `{"regression_result": "error"}` with exit 2 on `OSError`, `RuntimeError`, or `subprocess.TimeoutExpired`).

Out of scope:
- Modifying `clutch/mcp.py`, `clutch/ui/dashboard.css`, `vscode-clutchwork/`, or Antigravity's upstream proxy.
- Changing `tests/mcp_app_dashboard.js` or `tests/mcp_app_dashboard_switch_errors.js`.
- Committing the gitignored build output `clutch/ui/dashboard.html`.

## Scope fence
- clutch/ui/app.js
- tests/mcp_app_dashboard_proxy_recovery.js
- tests/integration/test_mcp_app_dashboard.py
- tests/regress_mcp_dashboard_proxy_recovery.py

## Acceptance criteria
1. `./dev.py test tests/integration/test_mcp_app_dashboard.py` passes `tests/mcp_app_dashboard_proxy_recovery.js`, proving that a thrown proxy error (`code: 14`, HTTP 503) on either a passive poll or a manual Refresh renders the `⚠ 14` `.notice` alert banner and is cleared/hidden automatically by the next successful passive poll (ruling out a stuck banner after connectivity recovers), while a manual Refresh server refusal (`result.isError: true`, `code: "bad_repo"`) still remains visible after a subsequent successful passive poll (ruling out clearing explicit domain errors on passive ticks).
2. `./dev.py test tests/integration/test_mcp_app_dashboard.py` proves that when `clutch_app_ui_state` (`action: "get"`) and the initial snapshot reject with a proxy 503 during `createDashboardApp()` boot, boot resolves instead of rejecting, schedules the refresh timer and `focus` listener, emits no `clutch_app_ui_state` `action: "set"` while unhydrated (ruling out overwriting saved preferences with defaults), and on a subsequent successful poll clears the transient error banner, renders the snapshot, completes deferred `clutch_app_ui_state` hydration before `boxInitialized` is set, and applies the saved section `order` and `open` state (including saved `box` open state) to the DOM (ruling out a permanently blank dashboard or ignored saved layout after a boot 503).
3. `./dev.py test tests/integration/test_mcp_app_dashboard.py` proves that passive `poll: true` ticks (timer interval and `window.focus`) for an unchanged `snap.root` invoke zero `clutch_app_config` (`action: "get"`) calls once config has loaded (ruling out redundant per-poll config RPCs), while initial boot, manual Refresh, switching to a different `snap.root`, Save `config.yaml`, and a passive poll immediately following a failed `clutch_app_config` fetch each invoke `clutch_app_config` (`action: "get"`) (ruling out marking `configRoot` loaded on a failed fetch).
4. `./dev.py test tests/integration/test_mcp_app_dashboard.py` passes existing `tests/mcp_app_dashboard.js` and `tests/mcp_app_dashboard_switch_errors.js` unchanged.
5. `uv run python tests/regress_mcp_dashboard_proxy_recovery.py` prints `{"regression_result": "pass"}` and exits 0 on the branch, and prints `{"regression_result": "defect"}` with non-zero exit on merge base.

## Verification
```
./dev.py test tests/integration/test_mcp_app_dashboard.py
```

## Definition of rejected
- Any change that clears an explicit user-action domain error (`result.isError: true`) on a passive background poll, breaking `tests/mcp_app_dashboard_switch_errors.js`.
- Any boot fallback that persists default UI state (`clutch_app_ui_state` `action: "set"`) before `clutch_app_ui_state` `action: "get"` has succeeded.
- Any polling change that stops `clutch_app_config` from loading on initial boot, manual Refresh, repo switch, or Save `config.yaml`.
- Any edit to files outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m

## Regression
```
uv run python tests/regress_mcp_dashboard_proxy_recovery.py
```
- carries: tests/regress_mcp_dashboard_proxy_recovery.py
- carries: tests/mcp_app_dashboard_proxy_recovery.js
