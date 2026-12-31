---
state: confirmed
source: human
priority: P3
kind: feature
---

## Depends on
- `panel-combiners`
- `multi-project-parallel-dispatch-merge`

## Context
- clutch/panel.py
- clutch/pipeline.py
- clutch/unified_serve.py::UnifiedServe
- docs/stage-panels-plan.md
- docs/how-clutch-works.md#8.2 Routing
- tests/unit/test_fileless_pipeline.py::Rig

## Goal / Why
Roadmap row 253 (`implement-best-of-n-v2`, release 0.9.0) replaces rejected row 87 for the fileless multi-project architecture (`docs/stage-panels-plan.md` sections 2-4). When `implement_panel_size` is greater than 1 (2 or 3), the fileless Implement stage creates isolated candidate worktrees at `worktrees/<project>/<stem>-m<k>` on branches `clutch/<stem>-m<k>`, records each candidate's `stage_handoffs` (`run_record:m<k>` and `checks:m<k>`), runs Check in memory under the project's `host_command_lock`, selects the winner with `clutch/panel.py::best_of_n` (passing Check, fewest soft findings, smallest inserted-line count, lowest member index), retires every non-winning candidate worktree and branch via `git.py`, and sends the winning candidate through Review and into `merge_queue[project_id]`. Today fileless Implement always runs a single worktree (`worktrees/<project>/<stem>`), leaving the `best-of-n` combiner in `clutch/panel.py` unused. Default `implement_panel_size` stays `1`, so existing single-candidate behavior is unchanged.

## Boundary contract
### Fileless best-of-N implement stage
- disposition: extend
- owner: clutch/pipeline.py
- consumers: clutch/unified_serve.py and callers of `run_fileless_ticket` / `execute_fileless_ticket`
- observable change: `worktree_dir(..., member=None)` and `branch_name(..., member=None)` format candidate paths `worktrees/<project>/<stem>-m<k>` and branches `clutch/<stem>-m<k>` when `member` is a non-negative integer (raising `ValueError` for negative `member`). Pure helper `count_inserted_lines(diff)` counts added lines from unified diff text. `run_implement(..., member=None)` and `run_check(..., member=None)` record candidate-scoped `stage_handoffs` (`run_record:m<k>`, `checks:m<k>`) and in-memory check metrics (`soft_findings`, `inserted_lines`). `run_implement_best_of_n(...)` runs `panel_size` (1..3) candidates, drops `ProviderCallError` members into `DroppedMember` (raising `PipelineError` if all members drop), selects the winner via `clutch/panel.py::best_of_n`, retires every non-winning worktree and branch via `git.py` (`worktree_remove` with `worktree_prune` fallback plus `branch_delete`), records `panel_facts` in `stage_handoffs`, and promotes the winning candidate's `run_record` and `checks` to canonical stages. `merge_squash(..., branch=None)` and `settle_already_satisfied(..., branch=None)` accept the winning candidate's branch name. `execute_fileless_ticket` and `run_fileless_ticket` accept `implement_panel_size: int = 1` (validating `1 <= implement_panel_size <= 3`), running `run_implement_best_of_n` when `> 1` and passing the winning `worktree` and `branch` into `merge_fn` (`merge_queue[project_id].submit`) or `merge_squash`.
- compatibility: default `member=None`, `branch=None`, and `implement_panel_size=1` preserve existing single-worktree paths, branch names, handoff stages, and callback signatures unchanged.
- acceptance: unit tests cover helper formatting/validation, 3-candidate selection and tie-breaks, `ProviderCallError` drop and all-fail retirement, `already_satisfied` settlement, winning branch merge via `merge_queue`, and default single-worktree preservation.
- tests: tests/unit/test_implement_best_of_n.py
- post-merge source of truth: clutch/pipeline.py

### UnifiedServe best-of-N dispatch
- disposition: extend
- owner: clutch/unified_serve.py
- consumers: workspace serve loops driving `UnifiedServe`
- observable change: `UnifiedServe.__init__` accepts `implement_panel_size: int = 1` (validating `1 <= implement_panel_size <= 3`) and passes it into `self.execution` so dispatched `execute_fileless_ticket` runs use best-of-N candidate worktrees and submit the winning candidate into `self.merge_queue(project_id)`.
- compatibility: default `implement_panel_size=1` preserves existing dispatch and merge behavior unchanged.
- acceptance: unit test runs `UnifiedServe` with `implement_panel_size=2` and verifies the winning candidate enters `merge_queue[project_id]` while the losing candidate worktree and branch are retired.
- tests: tests/unit/test_implement_best_of_n.py
- post-merge source of truth: clutch/unified_serve.py

## Scope in / Scope out
### Scope in
- `clutch/pipeline.py`:
  - Extend `worktree_dir(worktrees_root, project_slug, stem, *, member: int | None = None)` and `branch_name(stem, *, member: int | None = None)` to append `-m{member}` when `member is not None`, refusing `member < 0` with `ValueError`.
  - Add pure `count_inserted_lines(diff: str) -> int` that counts added lines in a unified diff (hunk-aware when `@@ ` headers are present so `+++ b/...` headers are excluded while added lines beginning with `++` inside a hunk are counted; plain `+` line counting excluding `+++ ` when no hunk headers exist).
  - Factor shared worktree/branch cleanup into `_cleanup_worktree(git, repo, worktree, branch)` using `git.worktree_remove` (with `git.worktree_prune` fallback on `GitError`) and `git.branch_delete` when `refs/heads/{branch}` exists.
  - Extend `run_implement` and `run_check` with optional `member: int | None = None`. When `member is not None`, use the candidate worktree/branch, store handoffs under `run_record:m{member}` and `checks:m{member}`, and compute `soft_findings` (`len(record.get("findings", ()))`) and `inserted_lines` (`count_inserted_lines(await git.diff(worktree, revision["base_sha"], "HEAD"))`) in memory on the check payload.
  - Add `BestOfNSelection(_Result)` and `run_implement_best_of_n(...)` reusing `clutch.panel.Candidate`, `DroppedMember`, `PanelMember`, and `best_of_n`: run `panel_size` (1..3) candidates, drop `ProviderCallError` failures into `DroppedMember` (retiring their worktree/branch and raising `PipelineError` if all members drop), skip host check commands for `premise_failed` / `incomplete` candidates (recording `checks:m<k>` with `passed=False`), select the winner with `best_of_n`, retire every non-winning candidate worktree and branch via `_cleanup_worktree`, record `panel_facts` in `stage_handoffs`, and promote the winner's `run_record` and `checks` to canonical stages (or record canonical failing `run_record`/`checks` when `kept_index is None`).
  - Extend `merge_squash` and `settle_already_satisfied` with optional `branch: str | None = None` defaulting to `branch_name(ticket["stem"])`.
  - Extend `execute_fileless_ticket` and `run_fileless_ticket` with optional `implement_panel_size: int = 1` (validating `1 <= implement_panel_size <= 3`). When `implement_panel_size > 1`, invoke `run_implement_best_of_n`; if `kept_index is None`, return the terminal non-ok outcome when all surviving candidates shared `premise_failed` or `incomplete`, otherwise proceed to diagnose/escalate without calling `code_review_fn` or `merge_fn`; if `kept_index is not None`, run `settle_already_satisfied` (for `already_satisfied`) or `run_review` and `merge_fn` / `merge_squash` with the winning candidate's `worktree` and `branch`.
- `clutch/unified_serve.py`:
  - Add `implement_panel_size: int = 1` to `UnifiedServe.__init__`, validating `1 <= implement_panel_size <= 3` and including `implement_panel_size` in `self.execution`.
- `docs/how-clutch-works.md`:
  - Update section 8.2 (`Routing`) to note that fileless `implement` supports `best-of-n` candidate worktrees (`worktrees/<project>/<stem>-m<k>`), in-memory Check selection via `clutch/panel.py::best_of_n`, retirement of losing candidates, and submission of the winning candidate to `merge_queue[project_id]`.
- `docs/stage-panels-plan.md`:
  - Update the `Status` and `Roadmap` sections to record `implement-best-of-n-v2` (row 253, release 0.9.0) replacing rejected row 87 and landing fileless best-of-N implementation.
- `tests/unit/test_implement_best_of_n.py`:
  - New fake-driven unit test module covering all helpers, best-of-N selection and tie-breaks, `ProviderCallError` drops, all-fail retirement, `already_satisfied` settlement, `merge_queue[project_id]` integration through `UnifiedServe`, and default `implement_panel_size=1` compatibility.

### Scope out
- Modifying `clutch/panel.py` (`best_of_n` is already implemented and unit-tested).
- Modifying `clutch/config.py`, `clutch/workspace.py`, `clutch/git.py`, `tests/git_fake.py`, or the legacy non-fileless `clutch/stages.py` / `clutch/runner.py`.
- Side-by-side LLM review of multiple candidates.
- Changing the default panel size (`1`).
- Adding tests to any existing test file (including the 7 hot test files).

## Scope fence
- clutch/pipeline.py
- clutch/unified_serve.py
- docs/how-clutch-works.md
- docs/stage-panels-plan.md
- tests/unit/test_implement_best_of_n.py

## Acceptance criteria
1. `worktree_dir(root, "demo", "fix", member=2)` returns `root / "demo" / "fix-m2"` and `branch_name("fix", member=2)` returns `"clutch/fix-m2"` (not `root / "demo" / "fix"` or `"clutch/fix"`), negative `member` raises `ValueError`, and `count_inserted_lines` counts added lines in unified diffs while excluding `+++ b/...` file headers and counting added lines starting with `++` inside hunks (not counting file headers as insertions), checked by `./dev.py test tests/unit/test_implement_best_of_n.py -k helpers`.
2. `run_implement_best_of_n` with `panel_size=3` creates worktrees `<stem>-m0`, `<stem>-m1`, and `<stem>-m2` on branches `clutch/<stem>-m0..m2`, records `run_record:m0..m2`, `checks:m0..m2`, and `panel_facts` in `stage_handoffs`, selects the winning candidate by Check pass, then fewest soft findings, then smallest inserted-line count, then lowest member index (not always index 0 or a failing candidate), promotes the winner's `run_record` and `checks` to canonical stages, and retires exactly the 2 non-winning worktrees and branches via `git.worktree_remove` and `git.branch_delete` (not leaving losing worktrees or removing the winner), checked by `./dev.py test tests/unit/test_implement_best_of_n.py -k selection_and_retirement`.
3. When one candidate raises `ProviderCallError`, `run_implement_best_of_n` records it in `panel_facts["dropped"]` with its `failure_class`, retires its worktree and branch, and still selects a passing surviving candidate; when all candidates drop, it raises `PipelineError` after retiring all worktrees; when no surviving candidate passes Check, `kept_index` is `None` (not `0`), all candidate worktrees and branches are retired, and `execute_fileless_ticket` does not invoke `code_review_fn` or `merge_fn`, checked by `./dev.py test tests/unit/test_implement_best_of_n.py -k failure_and_drop`.
4. `execute_fileless_ticket` and `UnifiedServe` with `implement_panel_size=2` submit the winning candidate's `worktree` (`worktrees/<project>/<stem>-m<k>`) and `branch` (`clutch/<stem>-m<k>`) to `merge_queue[project_id]` / `merge_squash` (not the default `<stem>` or `clutch/<stem>`), settle `already_satisfied` winners on their candidate branch, leave merged tickets in state `"merged"` with all candidate worktrees and branches removed, and raise `ValueError` for `implement_panel_size` outside `1..3`, checked by `./dev.py test tests/unit/test_implement_best_of_n.py -k merge_queue`.
5. Default `implement_panel_size=1` in `execute_fileless_ticket` and `UnifiedServe` creates only `worktrees/<project>/<stem>` on `clutch/<stem>`, writes no `run_record:m0` or `panel_facts` handoff, and keeps existing fileless pipeline and unified-serve unit suites green, checked by `./dev.py test tests/unit/test_implement_best_of_n.py tests/unit/test_fileless_pipeline.py tests/unit/test_unified_serve.py tests/unit/test_multi_project_parallel_serve.py`.
6. `docs/how-clutch-works.md` (section 8.2) and `docs/stage-panels-plan.md` (`Status` and `Roadmap`) document fileless best-of-N implementation (`implement-best-of-n-v2`, `worktrees/<project>/<stem>-m<k>`, `stage_handoffs`, and `merge_queue[project_id]`), verified by reading `docs/how-clutch-works.md` and `docs/stage-panels-plan.md`.

## Verification
```
./dev.py test tests/unit/test_implement_best_of_n.py tests/unit/test_fileless_pipeline.py tests/unit/test_unified_serve.py tests/unit/test_multi_project_parallel_serve.py
```

## Definition of rejected
The branch is rejected if default (`implement_panel_size=1`) behavior changes, if any non-winning candidate worktree or branch is left behind after selection, if `count_inserted_lines` or selection reads the clock or disk, if any test touches real git/processes/network or adds code to the 7 hot test files, or if a winning candidate enters `merge_queue[project_id]` with the wrong branch name.

## Time budget
- expected: 15m
- stuck: 30m
