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
- clutch/merge.py::ApprovalGate
- clutch/merge.py::AdmissionBoundary
- clutch/git.py::Git
- tests/git_fake.py::GitFake
- tests/unit/test_git_fake.py
- tests/regression/test_mergequeue_external_main_move.py

## Goal / Why
When `MergeQueue._admit` rebases a reviewed branch onto `main`, it mutates the branch ref `<stem>` in place from `<pre_rebase_sha>` to `<post_rebase_sha>` before running host safety/integration checks or writing a `merge-regate` receipt. If `_admit` then exits without completing squash admission—for example because `main` moved on a non-ticket path and `_admit` re-offered `(ticket, attempt)`, or because `dirty_overlap`, a post-rebase gate, or cancellation unwound `_admit`—the branch ref `<stem>` remains at `<post_rebase_sha>`. On re-entry without a `HELD` receipt, `MergeQueue._admit` reads `reviewed = await ctx.git.rev_parse(ctx.repo, stem)` and gets `<post_rebase_sha>`, while `review.md` on `main` pins `<pre_rebase_sha>`. `ApprovalGate` then fails merge with `correctness_review: the approval pins <pre_rebase_sha>, the branch head is <post_rebase_sha>`, forcing clean Attempt-0 runs into unnecessary Diagnose + Attempt-1 cycles after spending ~2,150s on host checks.

Reset the worktree branch ref back to its pre-rebase SHA whenever `MergeQueue._admit` exits after rebasing without completing squash admission, so a clean rebase never invalidates the pinned `ApprovalGate` SHA on re-entry and refusals leave both `main` and the branch untouched.

## Boundary contract
### Git worktree reset seam
- disposition: extend
- owner: clutch/git.py
- consumers: clutch/mergequeue.py, tests/git_fake.py
- observable change: add `async def reset_hard(self, dir: Path, rev: str) -> None` to `Git` (validating `rev` through `_ref` and running `git -C <dir> reset --hard <rev>`) and matching `reset_hard` signature to `GitFake`.
- compatibility: additive method on `Git` and `GitFake`; existing callers and `tests/unit/test_git_fake.py` parity checks remain valid.
- acceptance: `Git.reset_hard` invokes `git -C <dir> reset --hard <rev>`, rejects empty or option-shaped refs via `_ref`, and matches `GitFake.reset_hard` signature parity.
- tests: unit tests in `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`.
- post-merge source of truth: clutch/git.py

### Merge queue admission branch rollback
- disposition: extend
- owner: clutch/mergequeue.py
- consumers: clutch/serve.py, clutch/merge.py
- observable change: `MergeQueue._admit` captures `pre_rebase = await ctx.git.rev_parse(ctx.repo, stem)` before rebasing, marks `rebased = True` once rebase completes, marks `admitted = True` as soon as `merge.write_squash` returns (in the inline path directly, and in the serve path via an optional `on_squashed` callback invoked by `_finish` immediately after `merge.write_squash` returns—before post-squash `rev_parse`, `TreeMismatch`, or `merge.retire`—as well as when `_finish` returns normally for mocked callers), and in `finally:` runs a cancellation-shielded `ctx.git.reset_hard(worktree, pre_rebase)` whenever `not rebasing and rebased and not admitted and pre_rebase is not None`.
- compatibility: successful admissions (inline and serve), post-squash `TreeMismatch` holds, and post-squash errors in `_finish` behave identically without resetting the worktree; `_finish`'s optional `on_squashed=None` parameter preserves all existing 5- and 6-argument callers; `HELD` receipt re-entry still reads `reviewed` from `receipts[-1]["reviewed_sha"]` while restoring `stem` to `pre_rebase` on incomplete exit; `ApprovalGate` contract is unchanged.
- acceptance: re-entering `MergeQueue._admit` after a `main`-move re-offer passes `ApprovalGate` with `<pre_rebase_sha>` and squashes cleanly; gate refusal, `dirty_overlap`, and `CancelledError` after rebase restore `stem` to `<pre_rebase_sha>`; successful admission, post-squash `TreeMismatch`, and any non-`TreeMismatch` exception raised by `_finish` after `write_squash` do not call `reset_hard`.
- tests: unit tests in `tests/unit/test_mergequeue_reset_on_incomplete_admit.py` and carried regression reproducer in `tests/regression/mergequeue_reset_branch_on_incomplete_admit.py`.
- post-merge source of truth: clutch/mergequeue.py

## Scope in / Scope out
Scope in:
- `clutch/git.py`:
  - Add `async def reset_hard(self, dir: Path, rev: str) -> None` running `await self._run(dir, "reset", "--hard", _ref(rev))`.
- `tests/git_fake.py`:
  - Add matching `@_method(None) async def reset_hard(self, dir: Path, rev: str) -> None` to `GitFake` to maintain parity with `Git`.
- `clutch/mergequeue.py`:
  - In `MergeQueue._admit`, capture `pre_rebase = await ctx.git.rev_parse(ctx.repo, stem)` before rebasing (using `reviewed = receipts[-1]["reviewed_sha"] if receipts else pre_rebase`).
  - Track `rebased = False` (set `True` when rebase finishes without error) and `admitted = False`.
  - Add an optional keyword-only `on_squashed: Callable[[], None] | None = None` parameter to `MergeQueue._finish`, calling `on_squashed()` immediately after `merge.write_squash(...)` returns (before `rev_parse`, `diff`, `TreeMismatch`, or `merge.retire`).
  - Set `admitted = True` immediately after `merge.write_squash` returns in the inline path, and in the serve path via `on_squashed` passed to `self._finish(...)` (plus right after `self._finish(...)` returns for callers that mock `_finish`).
  - In `_admit`'s `finally:` block, when `not rebasing and rebased and not admitted and pre_rebase is not None`, run `ctx.git.reset_hard(worktree, pre_rebase)` wrapped in `asyncio.create_task` + `asyncio.shield` (matching the existing `rebase --abort` cancellation-shielding pattern).
- `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`:
  - New in-memory unit tests covering:
    1. `Git.reset_hard` argv shape (`git -C <dir> reset --hard <rev>`) and `_ref` rejection of empty/option-shaped refs via fake `ProcessExec`.
    2. Stateful branch ref across two `MergeQueue.process()` passes when `main` moves on a non-ticket path during pass 1: pass 1 resets `<stem>` to `<pre_rebase_sha>` on re-offer, and pass 2 passes real `ApprovalGate` and squashes with `reviewed_sha == <pre_rebase_sha>`.
    3. Gate failure (safety/integration) and `dirty_overlap` refusal (both serve and inline `merge.merge` paths) reset `<stem>` back to `<pre_rebase_sha>`.
    4. `asyncio.CancelledError` raised after rebase and before `write_squash` shields and completes `reset_hard(worktree, pre_rebase)`.
    5. Successful squash admission, post-squash `TreeMismatch`, and a non-`TreeMismatch` exception raised by `_finish` after `write_squash` (e.g., `GitError` in `merge.retire` or post-squash `rev_parse`) do not call `reset_hard`.
    6. `HELD` receipt re-entry preserves `receipt["reviewed_sha"]` as `reviewed` and resets to `pre_rebase` on incomplete exit.
- `tests/regression/mergequeue_reset_branch_on_incomplete_admit.py`:
  - Carried in-memory regression reproducer speaking the `regression_result` JSON protocol: uses a self-contained stateful fake git (not depending on `GitFake.reset_hard` so it runs cleanly on the merge base), simulates a clean rebase mutating `<stem>` from `<pre_rebase_sha>` to `<post_rebase_sha>`, a non-ticket `main` move triggering re-offer, and a second `MergeQueue.process()` pass with real `ApprovalGate` checking `review.md` pinned to `<pre_rebase_sha>`; emits `{"regression_result": "pass"}` (exit 0) when pass 2 succeeds with `outcome == "ok"` and `write_squash` called, and `{"regression_result": "defect"}` (exit 1) when pass 2 fails `correctness_review`.

Scope out:
- Do not modify `clutch/merge.py` or weaken `ApprovalGate`'s `review.reviewed_sha == artifact.reviewed_sha` check.
- Do not add new journal event types or change `merge-regate` receipt schemas.
- Do not modify `tests/integration/test_mergequeue.py` or other hot test files.

## Scope fence
- clutch/git.py
- clutch/mergequeue.py
- tests/git_fake.py
- tests/unit/test_mergequeue_reset_on_incomplete_admit.py
- tests/regression/mergequeue_reset_branch_on_incomplete_admit.py

## Acceptance criteria
1. `Git.reset_hard(dir, rev)` executes `git -C <dir> reset --hard <rev>`, rejects empty or `-`-prefixed refs with `ValueError`, and matches `GitFake.reset_hard` signature parity (checked by `./dev.py test tests/unit/test_git_fake.py tests/unit/test_mergequeue_reset_on_incomplete_admit.py`).
2. When `main` moves on a non-ticket path during `MergeQueue._admit` and `_admit` re-offers the ticket, `reset_hard(worktree, pre_rebase)` restores `<stem>` to `<pre_rebase_sha>` so the subsequent `MergeQueue.process()` pass satisfies real `ApprovalGate` and returns `outcome="ok"` rather than `gate_failed` with `correctness_review` (checked by `./dev.py test tests/unit/test_mergequeue_reset_on_incomplete_admit.py`).
3. Post-rebase gate refusal, `dirty_overlap` refusal (serve and inline), and `asyncio.CancelledError` before `write_squash` each invoke `reset_hard(worktree, pre_rebase)`, leaving `<stem>` at `<pre_rebase_sha>` rather than `<post_rebase_sha>` (checked by `./dev.py test tests/unit/test_mergequeue_reset_on_incomplete_admit.py`).
4. Successful squash admission, post-squash `TreeMismatch`, and a non-`TreeMismatch` exception raised by `_finish` after `write_squash` do not call `reset_hard`, and `HELD` receipt re-entry preserves `receipt["reviewed_sha"]` while resetting to `pre_rebase` on incomplete exit (checked by `./dev.py test tests/unit/test_mergequeue_reset_on_incomplete_admit.py`).
5. Existing mergequeue unit tests remain green (checked by `./dev.py test tests/unit/test_mergequeue_external_main_move.py tests/unit/test_merge_admission_params.py tests/unit/test_mergequeue_tree_check.py`).
6. The regression reproducer prints `{"regression_result": "pass"}` with exit 0 on the branch head and `{"regression_result": "defect"}` with non-zero exit on the merge base (checked by `uv run python tests/regression/mergequeue_reset_branch_on_incomplete_admit.py`).

## Verification
```
./dev.py test tests/unit/test_git_fake.py tests/unit/test_mergequeue_reset_on_incomplete_admit.py tests/unit/test_mergequeue_external_main_move.py tests/unit/test_merge_admission_params.py tests/unit/test_mergequeue_tree_check.py
```

## Definition of rejected
- `MergeQueue._admit` still leaves `<stem>` at `<post_rebase_sha>` after a `main`-move re-offer, refusal, or cancellation before `write_squash`.
- `ApprovalGate` is weakened to accept a post-rebase SHA instead of restoring the branch to `<pre_rebase_sha>`.
- `reset_hard` is called after `write_squash` succeeds (including on `TreeMismatch`) or while `rebasing` is still true.
- Any unit test under `tests/unit/` performs real git, subprocess, network, or repo-file disk I/O.

## Time budget
- expected: 12m
- stuck: 24m

## Regression
```
uv run python tests/regression/mergequeue_reset_branch_on_incomplete_admit.py
```
- carries: tests/regression/mergequeue_reset_branch_on_incomplete_admit.py
