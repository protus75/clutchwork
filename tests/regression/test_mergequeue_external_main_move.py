"""In-memory reproduction of a main move during admission."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Standalone in-memory reproduction where main moves during merge-queue admission, asserting the candidate is requeued rather than squashed
# relates: [clutch/merge.py, clutch/mergequeue.py, clutch/stages.py, tests/git_fake.py]
# owner: engine
# verified: 4101c980
# hash: ea9d60890595a4a5f9d2966b2b1b8922f7cce18ecbdebb431a3659a882f1b249

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from clutch import merge, mergequeue, stages
from tests.git_fake import GitFake


async def exercise(paths):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    main = iter(["base", "moved"])
    git = GitFake(rev_parse=lambda path, ref: next(main) if ref == "main" else {"work": "reviewed", "HEAD^{tree}": "tree", "main^{tree}": "tree", "HEAD": "candidate"}[ref], _run=paths)
    journal = SimpleNamespace(read=lambda: [], append=lambda *args, **kwargs: None)
    ctx = SimpleNamespace(repo="repo", worktree=lambda stem: "workspace", git=git, driver=SimpleNamespace(clock=lambda: now, journal=journal, effects=SimpleNamespace(recorded=lambda key: [])))
    ticket = SimpleNamespace(stem="work", scope_fence=[])
    queue = mergequeue.MergeQueue(SimpleNamespace(driver=ctx.driver), escalate=lambda event: None)
    queue.offer(ticket, attempt=2, ctx=ctx)
    evidence = SimpleNamespace(changed_files=["clutch/example.py"])
    report = SimpleNamespace(hard_failures=[], findings=[])
    squash = AsyncMock(return_value=SimpleNamespace(commit="commit"))
    with (
        patch.object(mergequeue, "authored_at", return_value={}),
        patch.object(mergequeue, "sort_key", return_value=0),
        patch.object(stages, "ticket_change_findings", AsyncMock(return_value=[])),
        patch.object(merge, "main_code_unchanged", AsyncMock(return_value=True)),
        patch.object(stages, "gather_safety_evidence", AsyncMock(return_value=evidence)),
        patch.object(merge, "read_candidate", return_value=None),
        patch.object(stages, "check_severity", return_value={}),
        patch.object(queue, "_scoped", return_value=(evidence, [])),
        patch.object(mergequeue, "run_gates", return_value=report),
        patch.object(queue, "host_checks", AsyncMock(return_value=([], []))),
        patch.object(queue, "_facts"),
        patch.object(stages, "served_review", AsyncMock(return_value=(None, None))),
        patch.object(merge, "dirty_overlap", AsyncMock(return_value=[])),
        patch.object(merge, "write_squash", squash),
        patch.object(merge, "retire", AsyncMock()),
    ):
        try:
            results = await queue.process()
            return queue, results, squash, None, journal
        except mergequeue.TreeMismatch as exc:
            return queue, [], squash, exc, journal


if __name__ == "__main__":
    queue, results, squash, error, journal = asyncio.run(exercise("docs/notes.md"))
    passed = not squash.called and error is None and "work" in queue.pending
    print(json.dumps({"regression_result": "pass" if passed else "defect"}))
    raise SystemExit(0 if passed else 1)
