---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- none

## Context
- clutch/stats.py::project_stats
- clutch/stats.py::collect_stats
- clutch/enginelog.py
- clutch/driver.py::Driver.stage
- clutch/help.py
- tests/integration/test_stats.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_tickets_tolerant_reader.py

## Goal / Why
`clutch view stats` gains an additive top-level `utilization` section computed from `stage_start` / `stage_end` lines in `engine.log`, so an operator can tell whether a `serve` loop is AI-bound or gate-bound.

Why: stats reports per-stage duration percentiles only. In a 7-day `serve` window (`max_runs: 2`) `check` p50 was 9.8m against `implement` p50 2.5m, and 0 `implement` calls ran for 63.4% of 52.5h of busy wall time; no current output shows that.

Definitions the section uses:
- A stage interval is a `stage_start` line paired with the next `stage_end` line of the same `stem`, `attempt` and `surface`. An unpaired start is dropped.
- Sessions: intervals sorted by start, clustered so that a gap of at least `idle_gap_minutes` (default 30) between the latest end so far and the next start begins a new session.
- `busy` is the wall-clock union of all intervals; `idle` is session span minus busy within sessions.
- Only intervals inside the stats window count (start at or after window start, end at or before now).

## Boundary contract
### Stats utilization section
- disposition: extend
- owner: clutch/stats.py::project_stats
- consumers: `clutch view stats` text, `--json` and `--tree` output, the extension Stats view through `stats_tree`, `tests/unit/test_help.py` (pins `stat` topics to the projection keys), the fake checkouts in `tests/unit/test_mcp_tools.py` and `tests/unit/test_tickets_tolerant_reader.py` that call `collect_stats`
- observable change: `project_stats` gains a keyword `stage_events` (default empty list of parsed engine.log dicts) and returns a new `utilization` key: `{"sessions": int, "span_hours": float, "busy_hours": float, "idle_hours": float, "implement_concurrency_pct": {"0": float, "1": float, "2+": float}, "union_hours": {"implement": float, "check": float, "merge": float}, "check_minutes": {"solo": summary-or-null, "overlapped": summary-or-null}}`. Percentages are of busy time and are 0.0 when busy is 0. `check_minutes.overlapped` summarizes (`n`, `p50`, `p90`, `max`, as `_summary`) `check` intervals that overlap any `implement` interval for the whole or part of their length; `solo` those that overlap none; each is `null` when empty. `collect_stats` reads the active `engine.log` and its rotated backups (`engine.log.1` .. `.3`) under `checkout.config.state_dir` through the checkout's filesystem seam (`checkout.fs.read_bytes`), treats an `OSError` for a missing file as no lines, and skips unparsable lines.
- compatibility: existing `stats` keys and values are unchanged; the section is additive. `tests/integration/test_stats.py` pins the top-level key list and gains the `utilization` entry. The two unit-test fake checkouts gain `config.state_dir` and an `fs` seam; no production fallback for a missing config or seam is added.
- acceptance: criteria 1-6
- tests: `tests/unit/test_stats_utilization.py`, `tests/integration/test_stats.py`, `tests/unit/test_help.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_tickets_tolerant_reader.py`
- post-merge source of truth: clutch/stats.py

### Stage interval helper
- disposition: create
- owner: clutch/stagetimes.py
- consumers: `clutch/stats.py::project_stats`; the `stats-merge-regate-split` ticket (second production consumer)
- observable change: pure functions `stage_intervals(records)` (pair start/end lines into `(surface, stem, attempt, start, end, fields)` tuples), and `union_seconds(intervals)` / `concurrency_seconds(intervals, surface)` over them; no I/O and no clock
- compatibility: new module, no existing consumer
- acceptance: criteria 1-4
- tests: `tests/unit/test_stats_utilization.py`
- closest existing: `clutch/stats.py::project_stats` pairs journal events only and cannot read engine.log; `clutch/observe.py` reads stage events for live display, not for interval math
- earning reason: two production consumers (utilization and the merge split) share the pairing; keeping it pure keeps it unit-testable
- post-merge source of truth: clutch/stagetimes.py

## Scope in / Scope out
Scope in:
- Create `clutch/stagetimes.py` as described.
- In `clutch/stats.py`, add the `stage_events` keyword and the `utilization` section; in `collect_stats`, read engine.log lines (active file plus backups, oldest first) through `checkout.fs.read_bytes` under `checkout.config.state_dir` and pass them in. Parse failures of a line skip that line.
- In `clutch/help.py`, add `"utilization"` to the `stat` topic with text: "Summarizes active serve sessions: busy and idle wall-clock hours, how often 0, 1 or 2+ implement stages ran at once, and solo versus overlapped check durations."
- In `tests/integration/test_stats.py`, add `"utilization"` to the pinned top-level key list; nothing else changes there.
- In `tests/unit/test_mcp_tools.py` (the `collect_stats` call near line 326) and `tests/unit/test_tickets_tolerant_reader.py` (the `_stats` call near line 69), give the `SimpleNamespace` fake checkout a `config` with `state_dir` pointing at an empty tmp dir and an `fs` seam whose `read_bytes` raises `OSError` for the absent engine.log; nothing else changes in those files.
- Update `docs/how-clutch-works.md` section 2 `view stats` row and `clutch/docs/host-running.md` `view stats` row to mention the utilization figures, and the `view stats` command help in `clutch/__main__.py` if its description lists sections.
- New tests in `tests/unit/test_stats_utilization.py` using in-memory records, no repo file reads.

Scope out:
- The idle-gap threshold is a module constant, not a config knob or CLI flag.
- No `getattr` fallback or second code path in `collect_stats` for a checkout without `config` or `fs`.
- `--split` output, journal-derived durations, and the extension JavaScript are untouched.
- Merge clean/regate split and ticket sizing are the `stats-merge-regate-split` and `stats-ticket-sizing` tickets.

## Scope fence
- clutch/stagetimes.py
- clutch/stats.py
- clutch/help.py
- clutch/__main__.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/integration/test_stats.py
- tests/unit/test_stats_utilization.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_tickets_tolerant_reader.py

## Acceptance criteria
1. Three `implement` intervals 10:00-10:30, 10:10-10:20 and 10:25-10:40 on one session give busy 10:00-10:40 (40m), with 2+ running during 10:10-10:20 and 10:25-10:30 (15m), so `implement_concurrency_pct` is `0` 0.0, `1` 62.5 and `2+` 37.5, not an interval-count weighting; checked by `tests/unit/test_stats_utilization.py`.
2. Two intervals separated by a 31m gap form 2 sessions and `idle_hours` is 0, while a 29m gap forms 1 session and `idle_hours` is about 0.483 (29m), not 0; checked by `tests/unit/test_stats_utilization.py`.
3. A `check` interval overlapping an `implement` interval lands in `check_minutes.overlapped` and one overlapping none lands in `solo`, not both; an empty side is `null`, not a zero summary; checked by `tests/unit/test_stats_utilization.py`.
4. A `stage_start` with no matching `stage_end`, and a line that is not JSON, are skipped without raising and do not change `busy_hours`; checked by `tests/unit/test_stats_utilization.py`.
5. `project_stats([], {}, {}, now=..., window="7d")["utilization"]` has `sessions` 0 and `busy_hours` 0.0 with no division error, `stats_tree` renders it, and the pinned key lists and help topics agree; checked by `tests/unit/test_stats_utilization.py`, `tests/integration/test_stats.py` and `tests/unit/test_help.py`.
6. The existing `collect_stats` / `_stats` callers with fake checkouts pass when engine.log is absent, yielding empty stage events; checked by `tests/unit/test_mcp_tools.py` and `tests/unit/test_tickets_tolerant_reader.py`.

## Verification
```
./dev.py test tests/unit/test_stats_utilization.py tests/integration/test_stats.py tests/unit/test_help.py tests/integration/test_help.py tests/unit/test_main_help.py tests/unit/test_mcp_tools.py tests/unit/test_tickets_tolerant_reader.py
```

## Definition of rejected
- Any existing `stats` key changes shape or value.
- Utilization reads the journal instead of engine.log stage lines, or adds a config knob or CLI flag.
- `collect_stats` gains a fallback path for a checkout lacking `config` or `fs` instead of the fakes being updated.
- The section lands without its help entry or doc rows.

## Time budget
- expected: 25m
- stuck: 50m
- reason: one new pure module plus one projection section and two fake-checkout updates; split from the merge split and sizing parts