---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
- bound-snapshot-status-history

## Context
- clutch/observe.py::snapshot
- tests/unit/test_snapshot_merged_cap.py

## Goal / Why
Make `snapshot["counts"]["merged"]` report the total settled ticket count across all history even when `merged_limit` caps the transmitted `rows`, matching `boxCounts` (which already reports total `pending`, `author`, `tombstone`, and `declined` counts regardless of `resolved_box_limit`).

Today `observe.snapshot` computes `counts["merged"]` from the capped `rows` list, so the Tickets header displays `100 merged` (or `20 merged` under the new default) instead of the true total, while the Suggestion Box header displays full totals. Reporting true totals in `counts["merged"]` keeps every header stat line accurate regardless of how much history is transmitted.

## Boundary contract
### Snapshot section counts (`observe.snapshot`)
- disposition: extend
- owner: clutch/observe.py
- consumers: `clutch view snapshot`, `clutch_snapshot`, `clutch_app_snapshot`, `clutch_open_dashboard`, `vscode-clutchwork`, `clutch/ui/app.js`
- observable change: `snapshot["counts"]["merged"]` equals the total number of settled (`merged` / `already_satisfied`) tickets in the journal (`history["merged"]["total"]`), regardless of `merged_limit` (including `merged_limit=0`). `counts` for `blocked`, `queued`, and `running` and `boxCounts` (`pending`, `author`, `tombstone`, `declined`) continue to report their full totals; `history["merged"]["shown"]` continues to report the number of merged rows transmitted in `rows`.
- compatibility: `counts` keeps the same four keys and integer values; `tests/unit/test_snapshot_merged_cap.py` (which previously asserted `capped["counts"]["merged"] == 2` for 5 settled tickets with `merged_limit=2`) is updated to expect `5`.
- acceptance: `observe.snapshot` reports total settled count in `counts["merged"]` and total box counts in `boxCounts` when `merged_limit` and `resolved_box_limit` are `0` or smaller than the totals, while `rows` and `box` remain capped.
- tests: `tests/unit/test_snapshot_merged_cap.py`, `tests/unit/test_snapshot_total_counts.py`
- post-merge source of truth: clutch/observe.py

## Scope in / Scope out
Scope in:
- `clutch/observe.py`: set `counts["merged"]` to the total settled ticket count (uncapped) instead of counting only transmitted merged `rows`.
- `tests/unit/test_snapshot_merged_cap.py`: update the `capped["counts"]["merged"]` assertion from `2` to `5` (total settled tickets) and update the file's meta purpose comment only via Check/meta if needed, keeping row-cap and menu-input assertions intact.
- `tests/unit/test_snapshot_total_counts.py`: add unit tests proving that when `merged_limit=0`, `merged_limit=2`, `resolved_box_limit=0`, and `resolved_box_limit=1`, `counts["merged"]` always equals the total settled ticket count and `boxCounts` always equals the total `pending`, `author`, `tombstone`, and `declined` counts while transmitted `rows` and `box` stay bounded.

Scope out:
- Dashboard UI rendering (`clutch/ui/app.js`, `vscode-clutchwork/`) — both already render `snap.counts` and `snap.boxCounts` verbatim.
- `history` truncation metadata (`bound-snapshot-status-history`).

## Scope fence
- clutch/observe.py
- tests/unit/test_snapshot_merged_cap.py
- tests/unit/test_snapshot_total_counts.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_snapshot_total_counts.py` passes and proves that with 5 settled tickets and 4 resolved + 1 pending Suggestion Box items, calling `observe.snapshot` with `merged_limit=0, resolved_box_limit=0` and `merged_limit=2, resolved_box_limit=1` returns `counts["merged"] == 5` (not `0` or `2`) and full `boxCounts` totals while `rows` contains `0` / `2` merged rows and `box` contains `1` / `2` box rows.
2. `./dev.py test tests/unit/test_snapshot_merged_cap.py` exits 0 with `capped["counts"]["merged"] == 5` and `len([r for r in capped["rows"] if r["section"] == "merged"]) == 2`.
3. `./dev.py test tests/unit/test_history_limits.py tests/integration/test_snapshot_merged_cap.py` exits 0.

## Verification
```
./dev.py test tests/unit/test_snapshot_total_counts.py tests/unit/test_snapshot_merged_cap.py tests/unit/test_history_limits.py tests/integration/test_snapshot_merged_cap.py
```

## Definition of rejected
- `counts["merged"]` still reflects the capped `rows` length instead of the total settled count.
- `boxCounts` stops reporting full totals across all Suggestion Box messages.
- `rows` or `box` stops respecting `merged_limit` / `resolved_box_limit`.

## Time budget
- expected: 6m
- stuck: 12m
