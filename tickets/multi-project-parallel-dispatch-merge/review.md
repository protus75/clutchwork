# Review: snag

The locks, merge queues, cross-project refs, self upgrade and docs all match the ticket, but `step()` rebuilds a new `Git` and `CommitLock` for every dispatch by reading private fields, which the ticket did not ask for, adds a defensive dual path, and breaks the ticket's promise that it works with the planned CommitLock retirement in either merge order.

## Findings

- [scope] clutch/unified_serve.py:15 The diff adds `from clutch.lockfile import CommitLock` to `clutch/unified_serve.py`. The ticket's merge-order section says this change only touches regions that do not overlap `retire-host-core-and-file-intake-commit-lock`. That ticket deletes `CommitLock` and the `Git(commit_lock=...)` parameter, and its caller list does not include `unified_serve.py`. Whichever ticket merges second, `unified_serve.py` will fail to import or the merge will conflict. Neither the Scope-in list nor the boundary contract asks for a new CommitLock dependency. (do instead: Do not import or construct `CommitLock` in `unified_serve.py`. Get per-project merge concurrency only from `ProjectMergeQueue` and `host_command_locks` as the ticket specifies. If the shared Git commit lock truly blocks merges in different projects, report that as a ticket conflict with the CommitLock retirement instead of working around it here.)
- [logic] clutch/unified_serve.py:448 On every dispatch, `step()` builds a fresh `Git` from private fields (`git._commit_lock`, `lock._clock`, `lock._sleep`, `git._exec`, `git._env`, `git._timeout`) behind an `isinstance(git, Git)` check. That check is a defensive dual path: fakes skip the rebuild, so unit tests never exercise it. Each ticket also gets its own `_main_write` asyncio lock, so main-branch writes in the same project are no longer serialized by the Git instance. The `<state_dir>/<project_id>/commit.lock` file is also no longer shared with other writers that use the configured lock file. The ticket asks only to pass `host_command_lock` and `merge_fn` into `execute_fileless_ticket`. (do instead: Pass `**self.execution` unchanged together with `host_command_lock=self.host_command_lock(pid)` and `merge_fn=self.merge_queue(pid).submit`. Remove the per-dispatch `Git` and `CommitLock` construction and the `isinstance` branch.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "240ee7cfc4cc287d5c34df0ec55baab02fd90be2",
  "stem": "multi-project-parallel-dispatch-merge",
  "reviewed_sha": "240ee7cfc4cc287d5c34df0ec55baab02fd90be2",
  "summary": "The locks, merge queues, cross-project refs, self upgrade and docs all match the ticket, but `step()` rebuilds a new `Git` and `CommitLock` for every dispatch by reading private fields, which the ticket did not ask for, adds a defensive dual path, and breaks the ticket's promise that it works with the planned CommitLock retirement in either merge order.",
  "findings": [
    {
      "code": "scope",
      "path": "clutch/unified_serve.py",
      "line": 15,
      "message": "The diff adds `from clutch.lockfile import CommitLock` to `clutch/unified_serve.py`. The ticket's merge-order section says this change only touches regions that do not overlap `retire-host-core-and-file-intake-commit-lock`. That ticket deletes `CommitLock` and the `Git(commit_lock=...)` parameter, and its caller list does not include `unified_serve.py`. Whichever ticket merges second, `unified_serve.py` will fail to import or the merge will conflict. Neither the Scope-in list nor the boundary contract asks for a new CommitLock dependency.",
      "paved_road": "Do not import or construct `CommitLock` in `unified_serve.py`. Get per-project merge concurrency only from `ProjectMergeQueue` and `host_command_locks` as the ticket specifies. If the shared Git commit lock truly blocks merges in different projects, report that as a ticket conflict with the CommitLock retirement instead of working around it here.",
      "kind": null,
      "unit": null
    },
    {
      "code": "logic",
      "path": "clutch/unified_serve.py",
      "line": 448,
      "message": "On every dispatch, `step()` builds a fresh `Git` from private fields (`git._commit_lock`, `lock._clock`, `lock._sleep`, `git._exec`, `git._env`, `git._timeout`) behind an `isinstance(git, Git)` check. That check is a defensive dual path: fakes skip the rebuild, so unit tests never exercise it. Each ticket also gets its own `_main_write` asyncio lock, so main-branch writes in the same project are no longer serialized by the Git instance. The `<state_dir>/<project_id>/commit.lock` file is also no longer shared with other writers that use the configured lock file. The ticket asks only to pass `host_command_lock` and `merge_fn` into `execute_fileless_ticket`.",
      "paved_road": "Pass `**self.execution` unchanged together with `host_command_lock=self.host_command_lock(pid)` and `merge_fn=self.merge_queue(pid).submit`. Remove the per-dispatch `Git` and `CommitLock` construction and the `isinstance` branch.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "snag"
}
```
