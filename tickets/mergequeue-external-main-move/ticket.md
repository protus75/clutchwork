---
state: confirmed
source: human
priority: P0
kind: bug
---

## Depends on
- none

## Context
- clutch/mergequeue.py::MergeQueue
- clutch/mergequeue.py::TreeMismatch
- clutch/serve.py::Serve.merge
- clutch/serve.py::Serve.merge_work
- clutch/merge.py::AdmissionBoundary
- tests/unit/test_mergequeue_tree_check.py
- tests/integration/test_serve_admission.py

## Goal / Why
When an external commit lands on `main` touching a path outside `tickets/` and `docs/roadmap.md` between a ticket's post-rebase check and `merge.write_squash` (observed twice on `clutchwork 0.6.3`: `strategy-2026-feedback-sleeves` and `vectorize-bullpen-leverage-24col` after external docs commit `2008dbb7`), `MergeQueue._finish` still squashes the ticket onto the moved `main`, journals `to: merged`, and then raises `TreeMismatch`. That uncaught `TreeMismatch` kills the `serve` merge consumer (`worker_failure` -> `serve_cleanup_failed` -> `engine_stop outcome: error: TreeMismatch`) and terminates the entire `serve` daemon even though the ticket already merged.

Fix both halves of the defect:
1. Before recording the merge receipt and calling `merge.write_squash`, check whether `main` has moved since `candidate_base` on any path outside `tickets/` and `docs/roadmap.md`. When it has, do not squash onto the stale base and do not emit `TREE_MISMATCH`; re-queue the ticket on `MergeQueue.pending` (preserving its context) so the queue re-rebases and re-checks it against the new `main`.
2. In `Serve.merge`, catch `TreeMismatch` so a post-squash tree mismatch hold never crashes the `serve` daemon loop: log the mismatch, leave the merge queue paused on the `TREE_MISMATCH` hold (`hold_id`) with the worktree unretired, settle the ticket's admission waiter cleanly, and keep `serve` alive to accept `resume --hold <hold_id>` or `stop`.

## Boundary contract
### Merge queue admission
- disposition: extend
- owner: clutch/mergequeue.py
- consumers: clutch/serve.py, clutch/merge.py
- observable change: before calling `merge.write_squash` in `MergeQueue._admit` (when `candidate_base` is set and the `merge/<stem>/<attempt>` effect is not already recorded), compare `candidate_base` against current `main`; if `main` moved on any path outside `tickets/` and `docs/roadmap.md`, skip `write_squash`, re-offer `(ticket, attempt)` onto `MergeQueue.pending` with its context, and return without appending to `MergeQueue.deliveries` or raising `TreeMismatch`. Genuine post-squash mismatches in `_finish` still record the `TREE_MISMATCH` hold, leave the worktree unretired, and raise `TreeMismatch`.
- compatibility: `MergeQueue._finish` still raises `TreeMismatch` on genuine post-squash tree mismatches, preserving direct queue callers and tests; `tickets/` and `docs/roadmap.md` moves on `main` continue to proceed without re-queueing.
- acceptance: an external commit on `main` outside `tickets/` and `docs/roadmap.md` between post-rebase check and `write_squash` causes re-queueing instead of squashing or raising `TreeMismatch`; a `tickets/` or `docs/roadmap.md` commit proceeds to squash normally.
- tests: unit tests in `tests/unit/test_mergequeue_external_main_move.py` and carried regression reproducer in `tests/regression/test_mergequeue_external_main_move.py`.
- post-merge source of truth: clutch/mergequeue.py

### Serve merge consumer
- disposition: extend
- owner: clutch/serve.py
- consumers: clutch/serve.py daemon loop and control plane (`resume --hold`)
- observable change: `Serve.merge` catches `TreeMismatch` raised by `MergeQueue.process`, logs a `merge_tree_mismatch` event, delivers any already-completed deliveries plus delivers `exc.result` (`StageResult(outcome="ok", artifact=admission, ...)`) for `(exc.ticket, exc.attempt)` through `owner.consume_result` (which calls `AdmissionBoundary.deliver` so `runner.drive` returns `"merged"` without writing a second terminal), and keeps `serve` alive with the merge queue paused on `hold_id` and the worktree unretired until released by `resume --hold <hold_id>` or stopped cleanly.
- compatibility: `tests/integration/test_serve_admission.py` `test_serve_admission_holds_and_cleanup` (`case == "tree-mismatch"`) is updated from asserting daemon exit code 1, `failures == [TreeMismatch]`, and `rig.returns == []` after `release.set()` to asserting that `serve` stays alive (`failures == []`), delivers `("work", "merged")` into `rig.returns` with exactly one `to: merged` terminal and an unretired worktree, honors `resume --hold <hold_id>`, and exits 0 on clean stop.
- acceptance: a post-squash `TreeMismatch` pauses the merge queue with `TREE_MISMATCH` and `hold_id`, leaves the worktree unretired, does not crash `serve`, and allows clean `resume --hold <hold_id>` and `stop`.
- tests: `tests/unit/test_mergequeue_external_main_move.py` and `tests/integration/test_serve_admission.py`.
- post-merge source of truth: clutch/serve.py

## Scope in / Scope out
Scope in:
- `clutch/mergequeue.py`:
  - Add a pre-squash `main` movement check in `MergeQueue._admit` (when `tree_check` is true, `candidate_base` is not None, and `merge/<stem>/<attempt>` is not already recorded): if `current_main != candidate_base` and `git diff --name-only <candidate_base> <current_main>` includes any path outside `TICKETS_DIR` and `roadmap.ROADMAP` (or raises `GitError`), do not write the receipt or call `merge.write_squash`; instead re-queue `(ticket, attempt)` in `self.pending` (keeping `self.contexts[ticket.stem]`) and signal `MergeQueue.process` to break out of the current drain pass without appending a delivery so the ticket is re-admitted against the new `main` on the next pass (yielding cleanly to pause/stop checks between passes).
  - Preserve `TreeMismatch` behavior in `MergeQueue._finish` for genuine post-squash mismatches, and extend `TreeMismatch.__init__(self, message, *, ticket=None, attempt=None, result=None)` to store optional `ticket`, `attempt`, and `result` (`StageResult(outcome="ok", artifact=admission, findings=list(findings), cost=Cost(seconds=...))`) attributes when raised from `_finish`.
- `clutch/serve.py`:
  - Catch `TreeMismatch as exc` in `Serve.merge`, log `merge_tree_mismatch` with `stem` and `hold_id`, and when `exc.ticket is not None and exc.attempt is not None and exc.result is not None` append `(exc.ticket, exc.attempt, exc.result)` to `self.queue.deliveries` so the existing delivery loop runs `owner.consume_result(ticket, result, attempt=attempt)` (which calls `AdmissionBoundary.deliver`, letting `runner.drive` return `"merged"` without journaling a second terminal and letting `self.writers` clean up), then return from the poll pass without failing the merge consumer worker so `serve` stays alive.
- `tests/integration/test_serve_admission.py`:
  - Update the `case == "tree-mismatch"` branch of `test_serve_admission_holds_and_cleanup` to assert that `serve` does not crash: keep `rig.returns == []` while blocked at the `release` barrier, then after `release.set()` wait for `("work", "merged") in rig.returns` and stop cleanly via `finish(rig, run)`; replace the `await run == 1` exit-code assertion, `rig.returns == []` post-run assertion (for `tree-mismatch`, assert `rig.returns == [("work", "merged")]`), and `len(failures) == 1 and isinstance(failures[0], TreeMismatch)` check with asserting `failures == []`, exit code `0`, exactly one `to: merged` terminal, and the worktree still unretired (`workspace.exists()`).
- `tests/unit/test_mergequeue_external_main_move.py`:
  - New unit test file using fakes/in-memory seams covering: (a) external non-ticket commit on `main` between rebase and `write_squash` re-queues the ticket without calling `write_squash` or raising `TreeMismatch`; (b) `TICKETS_DIR` or `roadmap.ROADMAP` commit on `main` between rebase and `write_squash` still proceeds to `write_squash`; (c) `Serve.merge` catches `TreeMismatch`, keeps the daemon alive, settles the waiter, and leaves the queue paused on `hold_id`.
- `tests/regression/test_mergequeue_external_main_move.py`:
  - Carried regression reproducer speaking the `regression_result` JSON protocol: sets up an in-memory/fake `MergeQueue` where `main` moves on `docs/notes.md` between post-rebase check and `write_squash`, runs `MergeQueue.process()`, and emits `{"regression_result": "defect"}` (exit 1) if `write_squash` is called or `TreeMismatch` is raised, and `{"regression_result": "pass"}` (exit 0) if the ticket is re-queued without squashing or raising `TreeMismatch`.

Scope out:
- Do not change `MergeQueue._finish` tree-tolerance rules for `TICKETS_DIR` and `roadmap.ROADMAP`.
- Do not change inline `merge()` behavior used by `run` and `drain`.
- Do not modify `clutch/merge.py` or `tests/integration/test_mergequeue.py` or `tests/integration/test_mergequeue_tree_moved.py`.

## Scope fence
- clutch/mergequeue.py
- clutch/serve.py
- tests/integration/test_serve_admission.py
- tests/unit/test_mergequeue_external_main_move.py
- tests/regression/test_mergequeue_external_main_move.py

## Acceptance criteria
1. When `main` moves on a path outside `tickets/` and `docs/roadmap.md` between `candidate_base` and `write_squash`, `MergeQueue.process()` does not call `merge.write_squash`, does not raise `TreeMismatch`, does not pause the queue, and leaves the ticket re-queued in `MergeQueue.pending` (checked by `./dev.py test tests/unit/test_mergequeue_external_main_move.py`).
2. When `main` moves only on `tickets/` or `docs/roadmap.md` between `candidate_base` and `write_squash`, `MergeQueue.process()` proceeds to `merge.write_squash` and returns `outcome="ok"` rather than re-queueing (checked by `./dev.py test tests/unit/test_mergequeue_external_main_move.py`).
3. When a genuine post-squash `TreeMismatch` occurs during `serve`, `Serve.merge` catches `TreeMismatch`, records no worker failure (`failures == []`), keeps the `TREE_MISMATCH` hold and unretired worktree, honors `resume --hold <hold_id>`, and exits `0` on clean stop rather than crashing with exit code `1` (checked by `./dev.py test tests/integration/test_serve_admission.py -k tree-mismatch`).
4. Existing `MergeQueue._finish` direct-caller and tree-check tests remain green without modification (checked by `./dev.py test tests/unit/test_mergequeue_tree_check.py tests/integration/test_mergequeue_tree_moved.py`).
5. The regression reproducer prints `{"regression_result": "pass"}` with exit 0 on the branch head and `{"regression_result": "defect"}` with non-zero exit on the merge base (checked by `uv run python tests/regression/test_mergequeue_external_main_move.py`).

## Verification
```
./dev.py test tests/unit/test_mergequeue_external_main_move.py tests/unit/test_mergequeue_tree_check.py tests/integration/test_mergequeue_tree_moved.py tests/integration/test_serve_admission.py
```

## Definition of rejected
- `merge.write_squash` is still called when `main` moved outside `tickets/` and `docs/roadmap.md` since `candidate_base`.
- `Serve.merge` still lets `TreeMismatch` crash the `serve` daemon loop or leaves the ticket's `AdmissionBoundary` future unresolved on shutdown.
- `MergeQueue._finish` stops raising `TreeMismatch` or stops pausing with `TREE_MISMATCH` on genuine post-squash tree corruption.
- Any unit test under `tests/unit/` performs real git, subprocess, network, or repo-file disk I/O.

## Time budget
- expected: 20m
- stuck: 40m

## Regression
```
uv run python tests/regression/test_mergequeue_external_main_move.py
```
- carries: tests/regression/test_mergequeue_external_main_move.py
