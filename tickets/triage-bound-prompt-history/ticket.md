---
state: confirmed
source: human
priority: P0
kind: bug
---

## Depends on
none

## Context
- clutch/triage.py
- clutch/specs/__init__.py::RENDER_BOUND_CHARS
- clutch/specs/__init__.py::render
- clutch/box.py::read_registry
- clutch/status.py::latest_transitions
- tests/unit/test_triage_neighbors_block.py::test_settle_reuses_block
- tests/regress_status_optional_locks.py

## Goal / Why
At `2026-12-30T17:30:35Z` (`evidence/engine-log-render-over-bound.jsonl`, `run_seq: 1220`), `clutch engine serve` crashed and stopped with `outcome: error: RenderOverBound` (`rendered prompt is 401178 characters, over the bound 400000`) during Suggestion Box triage.

Root cause: `clutch/triage.py::_settle_pass` passes the entire unbounded `merged` stem list and the entire unbounded `decisions` registry (`tickets/decisions/*.md`) into `render(spec, ...)` for `clutch/specs/triage.md`. As merged tickets and decision records accumulate, the rendered prompt grows past `clutch/specs/__init__.py::RENDER_BOUND_CHARS` (400,000 characters), halting triage and stopping `serve`.

After this change, `_settle_pass` bounds the rendered `merged` and `decisions` prompt inputs by character budgets well below `RENDER_BOUND_CHARS`, keeping the newest entries and prepending an explicit omission marker line when older entries are omitted, while keeping the full untruncated `merged` set and `registry` list in Python for existing-record short-circuits and tombstone link resolution.

## Boundary contract
### Triage prompt history inputs
- disposition: extend
- owner: clutch/triage.py
- consumers: `clutch/triage.py::_settle_pass`, `clutch/specs/__init__.py::render`
- observable change: `_settle_pass` bounds the `merged` and `decisions` string inputs passed to `render(spec, ...)` to fixed character budgets (`MERGED_PROMPT_BUDGET_CHARS` and `DECISIONS_PROMPT_BUDGET_CHARS`, summing well below `RENDER_BOUND_CHARS`), keeping the newest entries and prepending an explicit omission marker line when older entries do not fit, while leaving small and empty inputs unchanged and retaining full untruncated `merged` and `registry` collections in Python for existing-record short-circuits and tombstone link resolution.
- compatibility: Restores triage completion on repositories with large merged and decision histories; empty and under-budget prompt inputs render identically to today; `clutch/specs/triage.md` and `TriageReply` are unchanged; tombstone link resolution against older omitted merged stems and decision records is preserved.
- acceptance: Rendering `clutch/specs/triage.md` with thousands of merged stems and decision records stays within `RENDER_BOUND_CHARS`, keeps the newest entries with an omission marker, and still resolves tombstone links against omitted older records and stems.
- tests: `tests/unit/test_triage_prompt_bound.py`, `tests/regress_triage_bound_prompt_history.py`
- post-merge source of truth: `clutch/triage.py`

## Scope in / Scope out
- In: `clutch/triage.py`:
  - Define module-level character budget constants `MERGED_PROMPT_BUDGET_CHARS = 40_000` and `DECISIONS_PROMPT_BUDGET_CHARS = 120_000` (leaving over 230,000 characters of headroom under `RENDER_BOUND_CHARS` for the template, `message`, `open_tickets`, `neighbors`, and `retry_findings`).
  - Add a pure helper `_bound_prompt_lines(lines: list[str], budget_chars: int, label: str) -> str` that takes lines ordered oldest-to-newest:
    - returns `""` when `lines` is empty;
    - returns `"\n".join(lines)` unchanged when `len("\n".join(lines)) <= budget_chars`;
    - otherwise keeps the longest contiguous suffix of newest entries that fits alongside a leading omission marker line `f"... ({omitted} older {label} omitted)"` so that `len(result) <= budget_chars` always holds (even if the newest single entry exceeds `budget_chars`).
  - Compute the full `merged` set from `last_states(history)` for tombstone link resolution, and build the `merged` prompt lines ordered oldest-to-newest by each merged stem's latest `STATE_TRANSITION` index in `history` (breaking ties by stem name), then bound with `_bound_prompt_lines(..., MERGED_PROMPT_BUDGET_CHARS, "merged stems")`.
  - Keep the full `registry` list from `read_registry(checkout.repo)` (after the `message.reopen` filter) for existing-record short-circuiting and tombstone link resolution. Build the `decisions` prompt lines ordered oldest-to-newest by a recency key that extracts the numeric box sequence from `r.id` (matching `-box-(\d+)` -> `(1, int(seq), r.id)`, fallback `(0, 0, r.id)`) so `declined-box-*` and `tombstone-box-*` interleave chronologically instead of lexicographically, format each line as `f"{r.id}: {r.kind}, link={r.link}, {body.splitlines()[0] if body else ''}"`, and bound with `_bound_prompt_lines(..., DECISIONS_PROMPT_BUDGET_CHARS, "decisions")`.
  - Keep `clutch/triage.py` free of any `dev.py` mentions.
- In: new `tests/unit/test_triage_prompt_bound.py`:
  - Unit tests using fakes and `tmp_path` only (never reading repo files from disk, spawning subprocesses, or opening sockets). Construct the triage `Spec` from an inline template string passed to `clutch.specs.load_spec(...)` with the same six data blocks (`message`, `open_tickets`, `merged`, `decisions`, `neighbors`, `retry_findings`) so `clutch.specs.render` runs for real without disk I/O.
  - Cover: (1) empty and under-budget `merged`/`decisions` pass through unchanged with no omission marker; (2) over-budget `merged` (e.g. 2,000 stems) and `decisions` (e.g. 2,000 interleaved `declined-box-*` and `tombstone-box-*` records with long summaries) stay within `MERGED_PROMPT_BUDGET_CHARS`, `DECISIONS_PROMPT_BUDGET_CHARS`, and `RENDER_BOUND_CHARS`, include the omission marker line, retain the newest merged stems by `history` order and the newest decisions across both `declined-box-*` and `tombstone-box-*`; (3) tombstone links targeting an omitted older merged stem or an omitted older committed decision record still resolve as `"tombstone"` (not `"declined"`); (4) existing-record short-circuit still resolves an omitted older record without calling `driver.run`; (5) `_bound_prompt_lines` stays within `budget_chars` even when the newest single line exceeds `budget_chars`.
- In: new `tests/regress_triage_bound_prompt_history.py`:
  - Carried regression reproducer. Puts repo root on `sys.path`, loads the triage prompt spec via `load_spec((SPECS_DIR / "triage.md").read_text())`, builds synthetic in-memory `history` (1,500 merged stems) and `registry` (1,500 `DecisionRecord`s with ~300-character summaries exceeding `RENDER_BOUND_CHARS`), and calls `asyncio.run(triage._settle_pass(...))` with a fake `driver.run` that invokes `stage.render(None, [])` (using real `clutch.specs.render`).
  - Prints `{"regression_result": "pass"}` and exits 0 when `stage.render(None, [])` succeeds and returns a prompt with `len(rendered) <= RENDER_BOUND_CHARS`.
  - Prints `{"regression_result": "defect"}` and exits 1 when `stage.render(None, [])` raises `RenderOverBound`.
  - Prints traceback to `sys.stderr`, prints `{"regression_result": "error"}` and exits 2 on any other exception or unexpected outcome.
- Out: `clutch/specs/triage.md` (no prompt spec edits or version bump); `RENDER_BOUND_CHARS` in `clutch/specs/__init__.py`; existing test files including `tests/integration/test_triage.py`; `open_tickets`, `neighbors`, and `message` formatting; other LLM stages (`clutch/author.py`, `clutch/stages.py`, `clutch/retro.py`).

## Scope fence
- clutch/triage.py
- tests/unit/test_triage_prompt_bound.py
- tests/regress_triage_bound_prompt_history.py

## Acceptance criteria
1. `uv run python tests/regress_triage_bound_prompt_history.py` prints `{"regression_result": "pass"}` and exits 0 on the branch head; it prints `{"regression_result": "defect"}` and exits 1 (not `pass`) when `_settle_pass` raises `RenderOverBound` on unbounded history, and prints `{"regression_result": "error"}` and exits 2 on unexpected failures.
2. `./dev.py test tests/unit/test_triage_prompt_bound.py` exits 0, proving that:
   - empty and under-budget `merged` and `decisions` render without an omission marker (ruling out spurious truncation);
   - over-budget `merged` and `decisions` stay within `MERGED_PROMPT_BUDGET_CHARS` and `DECISIONS_PROMPT_BUDGET_CHARS` with a leading omission marker, render within `RENDER_BOUND_CHARS` via real `clutch.specs.render` (not raising `RenderOverBound`), retain the newest merged stems by `history` transition order (not lexicographical tail), and retain the newest decisions across both `declined-box-*` and `tombstone-box-*` by sequence number (not dropping recent `declined-*` behind older `tombstone-*`);
   - tombstone links to omitted older merged stems and omitted older committed decision records still resolve as `"tombstone"` (not downgraded to `"declined"` with `unresolvable link`), and existing-record short-circuiting still finds older records without calling `driver.run`.
3. `./dev.py test tests/unit/test_triage_neighbors_block.py tests/unit/test_triage_tombstone_rejected.py tests/unit/test_triage_author_boundary.py tests/unit/test_triage_panel_use.py tests/integration/test_triage.py` exits 0, proving existing triage unit and integration behavior is preserved.

## Verification
```
uv run python tests/regress_triage_bound_prompt_history.py
./dev.py test tests/unit/test_triage_prompt_bound.py tests/unit/test_triage_neighbors_block.py tests/unit/test_triage_tombstone_rejected.py tests/unit/test_triage_author_boundary.py tests/unit/test_triage_panel_use.py tests/integration/test_triage.py
```

## Definition of rejected
Reject the branch if any of the following holds:
- `clutch/specs/triage.md` or `RENDER_BOUND_CHARS` is modified;
- tombstone link resolution or existing-record short-circuiting reads from the truncated prompt strings instead of the full `merged` set or full `registry`;
- decision ordering sorts purely lexicographically by `r.id` (dropping recent `declined-*` records whenever `tombstone-*` records fill the budget);
- `tests/unit/test_triage_prompt_bound.py` reads repo files from disk, spawns a subprocess, or opens a network connection;
- `tests/regress_triage_bound_prompt_history.py` prints `pass` on the merge base.

## Time budget
- expected: 12m
- stuck: 24m

## Regression
```
uv run python tests/regress_triage_bound_prompt_history.py
```
- carries: tests/regress_triage_bound_prompt_history.py
