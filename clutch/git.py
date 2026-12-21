"""All git access: argv lists, dir-pinned, through the process-exec seam."""

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path

from clutch.lockfile import CommitLock
from clutch.seams import ProcessExec


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


class GitError(Exception):
    def __init__(self, argv: list[str], rc: int, out: str, err: str) -> None:
        super().__init__(f"{argv} exited {rc}: {err.strip()}")
        self.argv = argv
        self.rc = rc
        self.out = out
        self.err = err


class NothingToCommit(GitError):
    """The requested paths match HEAD."""


class RebaseRefused(GitError):
    """The rebase failed and was aborted: the worktree sits on its own branch head. Re-run after main settles."""


def _ref(name: str) -> str:
    # A ref is a positional argv element; an option-shaped one would be parsed as a flag.
    if not name or name.startswith("-"):
        raise ValueError(f"refusing ref {name!r}: empty or option-shaped; pass a branch, tag, or sha")
    return name


class Git:
    def __init__(self, exec_: ProcessExec, *, env: Mapping[str, str], timeout: float | None, commit_lock: CommitLock) -> None:
        self._main_write = asyncio.Lock()
        self._commit_lock = commit_lock
        self._exec = exec_
        self._env = env
        self._timeout = timeout

    def main_write(self) -> asyncio.Lock:
        return self._main_write

    async def _call(self, dir: Path, *args: str, env: Mapping[str, str] | None = None) -> tuple[list[str], int, str, str]:
        argv = ["git", "-C", str(dir), *args]
        rc, out, err = await self._exec.run(argv, cwd=dir, env=self._env if env is None else env, timeout=self._timeout)
        return argv, rc, out, err

    async def _run(self, dir: Path, *args: str) -> str:
        argv, rc, out, err = await self._call(dir, *args)
        if rc != 0:
            raise GitError(argv, rc, out, err)
        return out

    async def init(self, dir: Path, *, branch: str) -> None:
        await self._run(dir, "init", "-b", _ref(branch))

    async def status_porcelain(self, dir: Path, *args: str) -> str:
        return await self._run(dir, "--no-optional-locks", "status", "--porcelain", *args)

    async def ls_files(self, dir: Path) -> list[str]:
        return (await self._run(dir, "ls-files")).splitlines()

    async def tree_id(self, dir: Path, index: Path) -> str:
        env = {**self._env, "GIT_INDEX_FILE": str(index)}
        for args in (("add", "-A"), ("write-tree",)):
            argv, rc, out, err = await self._call(dir, *args, env=env)
            if rc != 0:
                raise GitError(argv, rc, out, err)
        return out.strip()

    async def tree_changes(self, dir: Path, before: str, after: str) -> list[str]:
        return (await self._run(dir, "diff", "--name-only", _ref(before), _ref(after))).splitlines()

    async def rev_parse(self, dir: Path, rev: str) -> str:
        return (await self._run(dir, "rev-parse", "--verify", _ref(rev))).strip()

    async def merge_base(self, dir: Path, a: str, b: str) -> str:
        return (await self._run(dir, "merge-base", _ref(a), _ref(b))).strip()

    async def git_common_dir(self, dir: Path) -> Path:
        path = Path((await self._run(dir, "rev-parse", "--git-common-dir")).strip())
        return (dir / path).resolve() if not path.is_absolute() else path

    async def diff_names(self, dir: Path, base: str, stem: str) -> list[str]:
        out = await self._run(dir, "diff", "--name-only", f"{_ref(base)}...{_ref(stem)}")
        return out.splitlines()

    async def diff(self, dir: Path, base: str, stem: str) -> str:
        return await self._run(dir, "diff", f"{_ref(base)}...{_ref(stem)}")

    async def diff_stat(self, dir: Path, base: str, stem: str) -> str:
        return await self._run(dir, "diff", "--stat", f"{_ref(base)}...{_ref(stem)}")

    async def add(self, dir: Path, paths: Sequence[str]) -> None:
        async with self._commit_lock:
            await self._run(dir, "add", "--", *paths)

    async def commit(self, dir: Path, message: str, *, only: Sequence[str] = ()) -> str:
        async with self._commit_lock:
            return await self._commit(dir, message, only=only)

    async def commit_edit(self, dir: Path, message: str, *, only: Sequence[str], edit: Callable[[], Awaitable[None]]) -> str:
        """Edit and commit exact paths under both locks.

        The callback must not call a lock-taking Git writer, invoke a model, or run checks.
        """
        if not only:
            raise ValueError("commit_edit requires exact paths")
        async with self.main_write():
            async with self._commit_lock:
                await edit()
                return await self._commit(dir, message, only=only)

    async def _commit(self, dir: Path, message: str, *, only: Sequence[str] = ()) -> str:
        if only:
            await self._run(dir, "update-index", "--add", "--remove", "--", *only)
            argv, rc, out, err = await self._call(dir, "diff", "--cached", "--quiet", "HEAD", "--", *only)
            if rc == 0:
                raise NothingToCommit(argv, rc, out, err)
            if rc != 1:
                raise GitError(argv, rc, out, err)
        await self._run(dir, "commit", "-m", message, *(("--only", "--", *only) if only else ()))
        return await self.rev_parse(dir, "HEAD")

    async def previous_release_tag(self, dir: Path) -> str | None:
        argv, rc, out, err = await self._call(dir, "describe", "--tags", "--match", "v*", "--abbrev=0", "HEAD")
        if rc:
            if rc == 128 and ("No names found" in err or "No tags can describe" in err):
                return None
            raise GitError(argv, rc, out, err)
        return out.strip()

    async def merged_subjects(self, dir: Path, since: str | None) -> list[str]:
        revision = f"{_ref(since)}..HEAD" if since else "HEAD"
        out = await self._run(dir, "log", "--first-parent", "--format=%s%x00%(trailers:key=clutch-ticket,valueonly)%x1e", revision)
        result = []
        for record in out.split("\x1e"):
            subject, separator, trailer = record.strip("\n").partition("\0")
            if separator and trailer.strip():
                result.append(subject)
        return result

    async def merged_tickets(self, dir: Path) -> list[tuple[str, str]]:
        out = await self._run(dir, "log", "--first-parent", "--reverse", "--format=%H%x00%(trailers:key=clutch-ticket,valueonly)%x1e", "HEAD")
        result = []
        for record in out.split("\x1e"):
            sha, separator, trailer = record.strip("\n").partition("\0")
            lines = trailer.strip().splitlines()
            if separator and len(lines) == 1 and re.fullmatch(r"\S+", lines[0]):
                result.append((sha, lines[0]))
        return result

    async def ticket_touches(self, dir: Path) -> list[tuple[str, str, list[str]]]:
        out = await self._run(dir, "log", "--first-parent", "--reverse", "--format=%x1e%H%x00%(trailers:key=clutch-ticket,valueonly)%x00", "--name-only", "-z", "HEAD")
        result = []
        for record in out.split("\x1e"):
            parts = record.split("\0")
            if len(parts) < 3:
                continue
            sha, trailer = parts[:2]
            lines = trailer.strip().splitlines()
            if len(lines) == 1 and re.fullmatch(r"\S+", lines[0]):
                paths = parts[2:]
                if paths and paths[0] == "":
                    paths = paths[1:]
                if paths and paths[0].startswith("\n"):
                    paths[0] = paths[0][1:]
                result.append((lines[0], sha, [path for path in paths if path]))
        return result

    async def tag(self, dir: Path, name: str, message: str, target: str) -> None:
        await self._run(dir, "tag", "-a", _ref(name), "-m", message, _ref(target))

    async def branch_delete(self, dir: Path, name: str) -> None:
        await self._run(dir, "branch", "-D", _ref(name))

    async def worktree_add(self, dir: Path, path: Path, branch: str, start: str) -> None:
        await self._run(dir, "worktree", "add", "-b", _ref(branch), str(path), _ref(start))

    async def worktree_attach(self, dir: Path, path: Path, branch: str) -> None:
        await self._run(dir, "worktree", "add", str(path), _ref(branch))

    async def worktree_add_detached(self, dir: Path, path: Path, rev: str) -> None:
        await self._run(dir, "worktree", "add", "--detach", str(path), _ref(rev))

    async def worktree_remove(self, dir: Path, path: Path) -> None:
        """Cleanup is remove + prune, never rm -rf: a bare delete orphans the worktree metadata."""
        await self._run(dir, "worktree", "remove", "--force", str(path))
        await self.worktree_prune(dir)

    async def worktree_prune(self, dir: Path) -> None:
        await self._run(dir, "worktree", "prune")

    async def rebase(self, dir: Path, onto: str) -> None:
        argv, rc, out, err = await self._call(dir, "rebase", _ref(onto))
        if rc != 0:
            # Unchecked: a rebase refused before starting (e.g. dirty tree) has nothing to abort.
            await self._call(dir, "rebase", "--abort")
            raise RebaseRefused(argv, rc, out, err)

    async def restore(self, dir: Path, paths: Sequence[str], *, source: str) -> None:
        async with self._commit_lock:
            await self._run(dir, "restore", "--source", _ref(source), "--staged", "--worktree", "--", *paths)

    async def reset_hard(self, dir: Path, rev: str) -> None:
        await self._run(dir, "reset", "--hard", _ref(rev))

    async def rebase_stop_at_conflict(self, dir: Path, onto: str) -> None:
        """Leave genuine conflicts for the queue; other refusals abort before returning."""
        await self._rebase_step(dir, "rebase", _ref(onto))

    async def conflicted_paths(self, dir: Path) -> list[str]:
        out = await self._run(dir, "diff", "--name-only", "--diff-filter=U", "-z")
        return sorted(set(out.rstrip("\0").split("\0"))) if out else []

    async def rebase_continue(self, dir: Path) -> None:
        # GIT_EDITOR overrides core.editor, including an inherited interactive editor.
        await self._rebase_step(dir, "-c", "core.editor=true", "rebase", "--continue", env={**self._env, "GIT_EDITOR": "true"})

    async def _rebase_step(self, dir: Path, *args: str, env: Mapping[str, str] | None = None) -> None:
        argv, rc, out, err = await self._call(dir, *args, env=env)
        if rc != 0:
            if await self.conflicted_paths(dir):
                raise GitError(argv, rc, out, err)
            await self._call(dir, "rebase", "--abort")
            raise RebaseRefused(argv, rc, out, err)

    async def merge_squash(self, dir: Path, branch: str, message: str) -> str:
        async with self.main_write():
            async with self._commit_lock:
                await self._run(dir, "merge", "--squash", _ref(branch))
                return await self._commit(dir, message)

    async def push(self, dir: Path, remote: str, branch: str) -> None:
        await self._run(dir, "push", _ref(remote), _ref(branch))

    async def describe(self, dir: Path) -> str:
        """Diagnostics only: derives the lockfile instance_id for an untagged dev instance."""
        return (await self._run(dir, "describe", "--tags", "--always", "--dirty")).strip()

    async def first_parent_squashes(self, dir: Path, app_commit: str) -> list[dict]:
        """Read a bounded host candidate set; invalid identities are unattributed."""
        from clutch.tickets import stem_findings

        if re.fullmatch(r"[0-9a-f]{40}(?:\.\.[0-9a-f]{40})?", app_commit) is None:
            return []
        ancestry = (await self._run(dir, "rev-list", "--first-parent", "--reverse", "HEAD")).splitlines()
        endpoints = app_commit.split("..")
        if any(sha not in ancestry for sha in endpoints):
            return []
        end = ancestry.index(endpoints[-1])
        start = ancestry.index(endpoints[0]) + 1 if len(endpoints) == 2 else end
        if start > end:
            return []
        result = []
        for sha in ancestry[start : end + 1]:
            message = (await self._run(dir, "show", "-s", "--format=%B", sha)).rstrip("\n")
            # Only the final trailer paragraph supplies identity, never the subject.
            trailers = message.split("\n\n")[-1].splitlines()
            tickets = [line for line in trailers if line.lower().startswith("clutch-ticket")]
            reviewed = [line for line in trailers if line.lower().startswith("clutch-reviewed-sha")]
            if len(tickets) != 1 or len(reviewed) != 1:
                continue
            ticket = re.fullmatch(r"clutch-ticket: (\S+)", tickets[0])
            approval = re.fullmatch(r"clutch-reviewed-sha: ([0-9a-f]{40})", reviewed[0])
            if ticket is None or approval is None or stem_findings(ticket[1]):
                continue
            paths = await self._run(dir, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", sha)
            result.append({"ticket": ticket[1], "commit": sha, "reviewed_sha": approval[1], "paths": paths.rstrip("\0").split("\0") if paths else []})
        return result
