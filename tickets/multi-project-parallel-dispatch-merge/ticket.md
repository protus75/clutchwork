---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- serve-jit-author-and-impromptu-priority

## Context
- docs/workspace-mcp-plan.md#3.2
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#3.7
- docs/workspace-mcp-plan.md#4.
- clutch/unified_serve.py
- clutch/pipeline.py
- clutch/service.py
- clutch/tickets.py::_parse_ticket
- clutch/tickets.py::validate_ticket
- clutch/tickets.py::lint_memory
- clutch/tickets.py::STEM
- clutch/__main__.py::_command
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md#2.1 Verbs
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS
- tests/unit/test_main_help.py
- tests/unit/test_host_running.py
- tests/unit/test_readme.py
- tests/integration/test_help.py
- tests/unit/test_fileless_pipeline.py::test_happy_path

## Goal / Why
Deliver the second half of `docs/workspace-mcp-plan.md` Phase 4 (`docs/roadmap.md` row 241): isolate per-project check commands and squash-merges in `clutch/unified_serve.py` and `clutch/pipeline.py` with per-project `host_command_lock[project_id]` and `ProjectMergeQueue[project_id]` so 2+ registered projects run and merge concurrently without blocking each other while same-project runs serialize their host checks and `main` merges; complete cross-project `<project>:<stem>` `Depends on` gating across in-memory ticket linting (`clutch/tickets.py`), pipeline inventory (`clutch/pipeline.py`), and `UnifiedServe` dispatch; and ship explicit `clutch self upgrade --from <path-or-version>` (`clutch/service.py` + `clutch/__main__.py`) while guaranteeing zero implicit self-upgrade when `UnifiedServe` merges tickets into a registered Clutch checkout/branch.

Today `clutch/unified_serve.py` calls `pipeline.execute_fileless_ticket` directly with no per-project `host_command_lock` or `MergeQueue`, `clutch/tickets.py::lint_memory` and `clutch/pipeline.py::_inventory` reject cross-project `<project>:<stem>` dependencies, and there is no explicit `clutch self upgrade` command to drain the per-user service, close DuckDB, upgrade the global tool environment, and restart the service. Completing these four pieces finishes Phase 4 and unblocks Phase 5 (`cross-project-roadmap-fold`, `dashboard-workspace-impromptu-views`).

## Boundary contract
### Per-project concurrency, merge queues, and cross-project dispatch (`clutch/unified_serve.py`)
- disposition: extend
- owner: clutch/unified_serve.py
- consumers: Phase 5 deliverables (`cross-project-roadmap-fold`, `dashboard-workspace-impromptu-views`), unit tests, multi-project E2E integration tests
- observable change: Add `ProjectMergeQueue` (per-project async FIFO queue wrapping `merge_fn=pipeline.merge_squash`, where `submit(**kwargs)` forwards all keyword arguments unchanged to `merge_fn` so `exec_`, `env`, and `host_command_lock` reach `pipeline.merge_squash`, and `drain()` awaits active/queued merges cleanly). Extend `UnifiedServe` to maintain lazy per-project `host_command_locks: dict[str, asyncio.Lock]` and `merge_queues: dict[str, ProjectMergeQueue]`, passing each project's lock and merge queue (`self.merge_queue(candidate.project_id).submit`) into `pipeline.execute_fileless_ticket` so two tickets in the same project serialize host commands and `main` merges while two different projects execute checks and merge concurrently; extend `_frontier()` to return the 5-tuple `(ordered, urgent, existing, waiting, settled)` (updating both `author_frontier()` and `step()` unpackings) so `step()` also gates dispatch on every `revision["spec"].get("depends", ())` entry (normalized with `normalize_ref`) being in `settled`; drain per-project merge queues on `run(stop_event)` shutdown; and never trigger implicit self-upgrade or service re-exec when merging into a target project that is a Clutch checkout.
- compatibility: All existing `UnifiedServe` constructor parameters and method signatures remain backward-compatible; existing `tests/unit/test_unified_serve.py` and `tests/integration/test_unified_serve_e2e.py` call the real `pipeline.execute_fileless_ticket` (no monkeypatched fake signatures) and continue to pass unchanged.
- acceptance: Same-project concurrent tickets serialize `exec_.run` through `host_command_locks[project_id]` and serialize merges through `merge_queues[project_id]`, while distinct projects run `exec_.run` and merge concurrently; a Project B row or authored ticket depending on `proj-a:stem-a` stays unauthored/undispatched until `proj-a:stem-a` settles; merging into a registered Clutch checkout never restarts or re-execs the service.
- tests: `tests/unit/test_multi_project_parallel_serve.py`, `tests/integration/test_multi_project_parallel_e2e.py`, `tests/unit/test_unified_serve.py`
- post-merge source of truth: `clutch/unified_serve.py`

### Per-project locks, post-rebase checks, and cross-project inventory (`clutch/pipeline.py`)
- disposition: extend
- owner: clutch/pipeline.py
- consumers: `clutch/unified_serve.py`, `clutch/pipeline.py::run_fileless_ticket`, unit and E2E tests
- observable change: Extend `_inventory(db, project_id)` to include same-project stems (`stem` and `f"{slug}:{stem}"`) and cross-project `f"{other_slug}:{stem}"` keys across all registered projects in `db.list_tickets()` with normalized dependency and `runs_before` graphs so cross-project refs resolve and cycles are caught. Add optional `host_command_lock=None` to `run_check` (acquiring it around `test_argv` and `gate_argv` execution when provided), optional `exec_=None`, `env=None`, and `host_command_lock=None` to `merge_squash` (only when `exec_` is provided: read `head_before = await git.rev_parse(repo, project["default_branch"])` before rebase, and if `head_before != revision["base_sha"]`, re-run the project's check commands under `host_command_lock` after rebase and raise `PipelineError("Post-rebase checks failed")` on non-zero exit before `git.merge_squash`), and optional `host_command_lock=None` and `merge_fn=None` to `execute_fileless_ticket` (forwarding `host_command_lock` to `run_check`, calling `merge_fn(**stage, git=git, exec_=exec_, env=env, host_command_lock=host_command_lock)` when `merge_fn is not None`, and calling `merge_squash(**stage, git=git)` unchanged when `merge_fn is None`).
- compatibility: All new parameters are optional keyword arguments defaulting to `None`, and when `merge_fn is None` `execute_fileless_ticket` calls `merge_squash(**stage, git=git)` with zero extra `git.rev_parse` calls, preserving `tests/unit/test_fileless_pipeline.py::test_happy_path`'s exact 5-call `rev_parse` `side_effect` and all existing callers (`run_fileless_ticket`, `tests/integration/test_fileless_pipeline_e2e.py`).
- acceptance: `run_check` serializes host commands under `host_command_lock`; `merge_squash` skips post-rebase commands when `HEAD == base_sha`, runs them under `host_command_lock` when `HEAD != base_sha`, and aborts with `PipelineError` without merging when they fail; `_inventory` exposes `<other_slug>:<stem>` keys for cross-project `lint_memory`.
- tests: `tests/unit/test_multi_project_parallel_serve.py`, `tests/unit/test_fileless_pipeline.py`
- post-merge source of truth: `clutch/pipeline.py`

### Cross-project qualified dependency refs in in-memory lint (`clutch/tickets.py`)
- disposition: extend
- owner: clutch/tickets.py
- consumers: `clutch/pipeline.py::author_and_review`, `clutch/pipeline.py::run_rework`, `clutch/unified_serve.py::refresh_revision`, unit tests
- observable change: In `_parse_ticket`, `validate_ticket`, and `lint_memory`, add optional `project_slug: str | None = None` (default `None`), and when `known_stems is not None` (in-memory fileless lint), allow qualified `<project>:<stem>` references in `## Depends on` and `## Runs before` where both `<project>` and `<stem>` match `STEM` and the ref is present in `known_stems`, reject qualified self-edges (`dep == f"{project_slug}:{stem}"` as well as `dep == stem`), and normalize cycle-check graph keys and edges under `project_slug` so `depends_cycle(f"{project_slug}:{stem}", edges)` catches cross-project cycles (`proj-a:s -> proj-b:x -> proj-a:s`). File-based ticket validation (`known_stems is None`) remains strictly unchanged.
- compatibility: Purely additive optional parameter (`project_slug=None`) and relaxation restricted to in-memory `known_stems is not None` linting; all existing file-based `tickets/` validation and unit/integration ticket tests remain unchanged.
- acceptance: `tickets.lint_memory` accepts `- proj-a:base-api` in `## Depends on` when `"proj-a:base-api"` is in `known_stems`, rejects unknown `"proj-a:missing"`, malformed `"proj-a:bad:extra"`, qualified self-edge `"proj-a:s"` inside `proj-a`, and cross-project cycle `proj-a:s -> proj-b:x -> proj-a:s`.
- tests: `tests/unit/test_multi_project_parallel_serve.py`
- post-merge source of truth: `clutch/tickets.py`

### Service drain hook and explicit self-upgrade (`clutch/service.py`, `clutch/__main__.py`)
- disposition: extend
- owner: clutch/service.py, clutch/__main__.py
- consumers: operators running `clutch self upgrade --from <path-or-version>`, `StateService` shutdown, CLI help and command docs, unit tests
- observable change: Add optional `on_drain: Callable[[], Awaitable[None]] | None = None` to `StateService.__init__`, awaited inside `StateService.stop()` before closing `self.db` and releasing `self.lock`. Add `resolve_upgrade_target(source: str) -> str` and `async def upgrade_self(*, source: str, service_client: ServiceClient, exec_: ProcessExec, env: Mapping[str, str], socket_path: Path, cwd: Path | None = None, sleep=asyncio.sleep, clock=..., drain_timeout: float = 30.0) -> dict` in `clutch/service.py`: validates `source` (existing local path, semver -> `clutchwork==<version>`, or package spec), builds `["uv", "tool", "install", "--force", "--reinstall", target]`, sends `"shutdown"` to `service_client` (handling `ServiceUnavailable` as `was_running=False`), waits until the service drains and closes its socket/DuckDB when it was running, runs the upgrade argv via `exec_.run`, and restarts/verifies the service via `service_client.ping(ensure_started=True)`. Add the top-level `self` CLI group with `upgrade --from PATH_OR_VERSION` in `clutch/__main__.py` (plus optional `exec_: ProcessExec | None = None` on `main` for seam injection) and update `clutch/docs/host-running.md`, `README.md`, and `docs/how-clutch-works.md` per the `Docs follow commands` rule.
- compatibility: Purely additive CLI group `self` and subcommand `self upgrade`, additive `on_drain=None` on `StateService`, and additive `exec_=None` on `main`; legacy `clutch/serve.py` is untouched. `clutch/help.py` covers only VS Code extension / dashboard surfaces (`tests/integration/test_help.py` checks `COMMANDS` and `TOPICS` against `vscode-clutchwork/package.json`), so the CLI-only `self upgrade` command (like `service` and `project`) needs no `clutch/help.py` entry.
- acceptance: `clutch self upgrade --from <source>` drains a running service (awaiting `on_drain` before `db.close()`), runs `uv tool install --force --reinstall <target>` via `ProcessExec`, restarts the service with `ping(ensure_started=True)`, returns exit 0 with JSON summary, and exits 2 on missing local path, drain timeout, or non-zero installer exit; `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, and `tests/integration/test_help.py` all pass.
- tests: `tests/unit/test_multi_project_parallel_serve.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/service.py`, `clutch/__main__.py`, `clutch/docs/host-running.md`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_multi_project_parallel_e2e.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries remain unchanged.
- acceptance: `tests/integration/test_multi_project_parallel_e2e.py` executes real multi-repo git worktrees, concurrent merges, and `StateDB` under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes unchanged.
- tests: `tests/integration/test_multi_project_parallel_e2e.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/tickets.py`:
  - Add helpers `_valid_ref(ref: str, *, qualified: bool) -> bool` (when `qualified` is `True` and `":" in ref`, splits `project, _, target = ref.partition(":")` and returns `bool(STEM.fullmatch(project) and STEM.fullmatch(target))`; otherwise returns `bool(STEM.fullmatch(ref))`) and `_qualify_ref(ref: str, project_slug: str) -> str` (`ref` if `":" in ref` else `f"{project_slug}:{ref}"`).
  - Add optional keyword parameter `project_slug: str | None = None` to `_parse_ticket`, `validate_ticket`, and `lint_memory`.
  - In `_parse_ticket`: when `known_stems is not None`, allow `_valid_ref(dep, qualified=True)` in `## Depends on` and `_valid_ref(target, qualified=True)` in `## Runs before` when the ref is in `known_stems`, and reject a self-edge when `dep == stem or (project_slug is not None and dep == f"{project_slug}:{stem}")` (and likewise for `Runs before`). Leave file-based validation (`known_stems is None`) unchanged.
  - In `validate_ticket`: when `project_slug is not None`, normalize the `depends` and `runs_before` cycle-check graphs so every key and target without `":"` is qualified with `project_slug`, set `edges[f"{project_slug}:{stem}"] = [_qualify_ref(ref, project_slug) for ref in ...]`, and call `depends_cycle(f"{project_slug}:{stem}", edges)` so cross-project cycles (`proj-a:s -> proj-b:x -> proj-a:s`) are caught.
  - Nothing else changes in `clutch/tickets.py`.
- `clutch/pipeline.py`:
  - Update `_inventory(db, project_id)` to scan `db.list_tickets()` across all projects using `projects = {p["id"]: p["slug"] for p in db.list_projects()}` and `current_slug = projects[project_id]`:
    - Populate `known_stems` with `row["stem"]` and `f"{current_slug}:{row['stem']}"` for tickets in `project_id`, and `f"{other_slug}:{row['stem']}"` for tickets in other projects.
    - Build `depends` and `before` edge maps keyed by qualified `f"{slug}:{row['stem']}"` with each edge target qualified (`ref` if `":" in ref` else `f"{slug}:{ref}"`), and return `dict(known_stems=..., graphs=(depends, before), project_slug=current_slug)` (automatically forwarded via `**inventory` in `author_and_review`, `run_rework`, and `UnifiedServe.refresh_revision`).
  - Add optional `host_command_lock=None` to `run_check`: when provided, wrap the `for argv in [profile.get("test_argv"), *gates]:` command execution loop in `async with host_command_lock:`.
  - Add optional `exec_: ProcessExec | None = None`, `env: Mapping[str, str] | None = None`, and `host_command_lock=None` to `merge_squash`: ONLY when `exec_ is not None`, read `head_before = await git.rev_parse(repo, project["default_branch"])` before `git.rebase(worktree, project["default_branch"])`, and after a successful rebase, if `head_before != revision["base_sha"]`, run the project's `test_argv` and `gate_argv` commands in `worktree` (with `target_env(env or {}, profile)`, acquiring `host_command_lock` when provided), raising `PipelineError("Post-rebase checks failed")` if any command returns non-zero so `git.merge_squash` is never called on a broken rebase.
  - Add optional `host_command_lock=None` and `merge_fn=None` to `execute_fileless_ticket`: pass `host_command_lock=host_command_lock` to `run_check`, and on approved review call `await merge_fn(db=db, git=git, ticket_id=ticket_id, attempt_no=attempt, worktree=worktree, exec_=exec_, env=env, host_command_lock=host_command_lock)` when `merge_fn is not None`, else call `await merge_squash(**stage, git=git)` unchanged (preserving existing `test_fileless_pipeline.py::test_happy_path`'s 5-call `rev_parse` trace).
  - Never name `dev.py` in `clutch/pipeline.py`, and keep unit coverage >= 90%. Nothing else changes in `clutch/pipeline.py`.
- `clutch/unified_serve.py`:
  - Add `ProjectMergeQueue`: per-project FIFO async merge queue initialized with `project_id: str` and optional `merge_fn=pipeline.merge_squash`. Exposes `async def submit(**kwargs) -> dict` (enqueues a merge request with an `asyncio.Future`, starts a single per-project worker task if not running, forwards ALL `**kwargs` unchanged — including `exec_`, `env`, and `host_command_lock` — to `self.merge_fn(**kwargs)`, and awaits the future so same-project merges execute strictly serially in FIFO order while distinct projects run their own worker tasks concurrently) and `async def drain() -> None` (waits for all queued/active merges for that project to finish without cancelling them).
  - Extend `UnifiedServe`:
    - Maintain `self.host_command_locks: dict[str, asyncio.Lock] = {}` and `self.merge_queues: dict[str, ProjectMergeQueue] = {}`, with helpers `host_command_lock(project_id: str) -> asyncio.Lock` and `merge_queue(project_id: str) -> ProjectMergeQueue`.
    - When dispatching a ticket in `step()`, pass `host_command_lock=self.host_command_lock(candidate.project_id)` and `merge_fn=self.merge_queue(candidate.project_id).submit` into the real `pipeline.execute_fileless_ticket(...)` (existing tests in `tests/unit/test_unified_serve.py` do not monkeypatch `execute_fileless_ticket`).
    - Update `_frontier()` to return the 5-tuple `(order_candidates(...), urgent, existing, waiting, settled)` and update both `author_frontier()` and `step()` unpackings in the same change. In `step()`, skip adding a confirmed ticket to `ready` if any `dep` in `revision["spec"].get("depends", ())` resolves via `normalize_ref(item.project_slug, dep)` to a key not in `settled` (gating both authoring via row `depends_on` and dispatch via `revision["spec"]["depends"]` on cross-project `<project>:<stem>` dependencies).
    - In `run(stop_event)`: after awaiting `self.flying`, drain all `self.merge_queues.values()`.
    - Preserve zero implicit self-upgrade: merging into any registered project (including a separate Clutch checkout/branch) never re-execs or restarts `UnifiedServe`.
  - Never name `dev.py` in `clutch/unified_serve.py`, and keep unit coverage >= 90%.
- `clutch/service.py`:
  - Add optional `on_drain: Callable[[], Awaitable[None]] | None = None` to `StateService.__init__`; in `StateService.stop()`, after closing the Unix socket server and client connections and BEFORE `self.db.close()` / `self.lock.release()`, `if self.on_drain is not None: await self.on_drain()` (using `try/finally` so `self.db.close()` and `self.lock.release()` always run even if `on_drain` raises).
  - Add `resolve_upgrade_target(source: str) -> str`: strips `source`, rejects empty strings with `ServiceError(..., code="INVALID_REQUEST")`; if `source` looks like a local path (`source.startswith((".", "/", "~"))` or `Path(source).expanduser().exists()`), verifies the path exists (else raises `ServiceError(..., code="INVALID_REQUEST")`) and returns `str(Path(source).expanduser().resolve())`; if `source` matches bare semver (`re.fullmatch(r"\d+\.\d+\.\d+(?:[a-zA-Z0-9.+-]*)?", source)`), returns `f"clutchwork=={source}"`; otherwise returns `source`.
  - Add `async def upgrade_self(*, source: str, service_client: ServiceClient, exec_: ProcessExec, env: Mapping[str, str], socket_path: Path, cwd: Path | None = None, sleep=asyncio.sleep, clock=lambda: datetime.now(UTC), drain_timeout: float = 30.0) -> dict`:
    1. `target = resolve_upgrade_target(source)` and `argv = ["uv", "tool", "install", "--force", "--reinstall", target]`.
    2. Attempt `await service_client.call("shutdown", ensure_started=False)`: if `ServiceUnavailable`, set `was_running = False`; otherwise set `was_running = True` and poll `service_client.ping(ensure_started=False)` until `ServiceUnavailable` and `not Path(socket_path).exists()` (using `clock` and `sleep`, raising `ServiceError("Timed out waiting for service to drain and stop", code="INTERNAL_ERROR")` if `drain_timeout` expires).
    3. Run `rc, out, err = await exec_.run(argv, cwd=cwd or Path.cwd(), env=dict(env), timeout=None)`; if `rc != 0`, raise `ServiceError(f"Upgrade failed (exit {rc}): {(err or out).strip()}", code="INTERNAL_ERROR")`.
    4. Restart and verify the service via `service_info = await service_client.ping(ensure_started=True)`.
    5. Return `{"status": "upgraded", "source": source, "target": target, "argv": argv, "was_running": was_running, "service": service_info}`.
  - Never name `dev.py` in `clutch/service.py`, and keep unit coverage >= 90%.
- `clutch/__main__.py`:
  - Import `upgrade_self` from `clutch.service`.
  - Add optional `exec_: ProcessExec | None = None` keyword parameter to `main(...)`.
  - In `_parser()`: add top-level group `self` (`help="Manage the global Clutch installation"`, `description="Manage the global Clutch installation. Subcommands: upgrade."`, `epilog="Examples:\nclutch self upgrade --from 0.8.0"`) with subcommand `upgrade` registered via `_command(...)` (taking required `--from`, `dest="source"`, `metavar="PATH_OR_VERSION"`, `help="local checkout path or package version to install"`, with valid parseable `Examples:` such as `["clutch self upgrade --from 0.8.0"]`).
  - In `main(...)`: handle `args.verb == "self"` (zero checkout lock, zero `config.yaml` required): construct `ServiceClient` if `service_client is None`, run `asyncio.run(upgrade_self(source=args.source, service_client=service_client, exec_=exec_ or SubprocessExec(), env=env, socket_path=service_client.socket_path, cwd=repo, clock=clock))`, print JSON to stdout, return `0` on success or `_fail("self upgrade", str(exc))` (exit 2) on `(ServiceError, OSError, ExecutableNotFound)`.
  - Never name `dev.py` in `clutch/__main__.py`.
- Command documentation updates (do not hand-edit `clutch:meta` headers in `clutch/docs/host-running.md` or `docs/how-clutch-works.md`; Check owns them via `clutch meta refresh`):
  - `clutch/docs/host-running.md`: add `| \`self upgrade\` | Yes | Drain the per-user service, close DuckDB, upgrade the global Clutch tool environment from --from PATH_OR_VERSION, and restart the service. |` next to `service stop` / `project list` (exact match for `tests/unit/test_host_running.py::test_verb_table_matches_parser`, zero `dev.py` mentions).
  - `README.md`: add `uv run clutch self upgrade --from <path-or-version>` next to the `service` / `project` lines (above `## Developing clutch`, using only `uv run clutch self ...` so `tests/unit/test_readme.py` passes).
  - `docs/how-clutch-works.md`: add `| \`self upgrade\` | no | Drain the per-user service, close DuckDB, upgrade the global Clutch tool environment from --from PATH_OR_VERSION, and restart the service. |` in section `2.1 Verbs` next to `service` / `project`.
- Merge-order compatibility with unmerged tickets (`retire-host-core-and-file-intake-hostfiles`, `retire-host-core-and-file-intake-commit-lock`, and `retire-host-core-and-file-intake`):
  - Those tickets edit `clutch/__main__.py`, `clutch/tickets.py`, `README.md`, `docs/how-clutch-works.md`, and `clutch/docs/host-running.md` to remove `host core`, `CommitLock`, and file `intake`. This ticket touches only disjoint regions in those files (adding the `self` CLI group and `self upgrade` doc rows, and relaxing in-memory `known_stems is not None` refs in `clutch/tickets.py::_parse_ticket`). Neither merge order breaks the other.
- Create `tests/unit/test_multi_project_parallel_serve.py` (using `tmp_path` and in-memory fakes only; zero real subprocesses, sockets, or repo file reads):
  - Per-project `host_command_lock`: two concurrent tickets in Project A serialize `exec_.run` (max concurrent calls for Project A == 1, proven with an in-flight counter + `asyncio.sleep(0)`), while Project A and Project B overlap inside `exec_.run` concurrently (proven with an `asyncio.Event` barrier that would deadlock if they serialized!).
  - Per-project `ProjectMergeQueue`: two tickets in Project A serialize merges in strict FIFO order, while Project A and Project B merge concurrently (proven with an `asyncio.Event` barrier inside `merge_fn`!); verifies `ProjectMergeQueue.submit(**kwargs)` forwards `exec_`, `env`, and `host_command_lock` unchanged to its `merge_fn` (default `pipeline.merge_squash`) so post-rebase checks run under `host_command_lock` when reached through `UnifiedServe`; also verifies `merge_squash` skips post-rebase checks when `HEAD == base_sha`, runs post-rebase checks under `host_command_lock` when `HEAD != base_sha`, and raises `PipelineError("Post-rebase checks failed")` without calling `git.merge_squash` when post-rebase checks fail.
  - Cross-project `<project>:<stem>` `Depends on`: `tickets.lint_memory` accepts `- proj-a:base-api` when in `known_stems`, rejects unknown `proj-a:missing` and malformed `proj-a:bad:extra`; named test `test_cross_project_depends_cycle_and_self_edge_rejected` registers `proj-a` and `proj-b`, creates `proj-b:x` depending on `proj-a:s`, and asserts `tickets.lint_memory("s", ..., **pipeline._inventory(db, proj_a_id))` rejects both the cross-project cycle (`proj-a:s -> proj-b:x -> proj-a:s`) and the qualified self-edge (`- proj-a:s` inside `proj-a`); `UnifiedServe` keeps `proj-b:consumer` (depending on `proj-a:base-api`) unauthored until `proj-a:base-api` merges, and gates dispatch if a confirmed ticket's `spec["depends"]` names an unsettled cross-project dep.
  - Explicit `clutch self upgrade` and `StateService.on_drain`:
    - `resolve_upgrade_target` resolves an existing `tmp_path` directory to its resolved path, rejects a missing `./missing-path` with `ServiceError`, maps `"0.8.0"` to `"clutchwork==0.8.0"`, and preserves `"clutchwork>=0.8.0"`.
    - `StateService.stop()` awaits `on_drain` BEFORE closing `self.db` (verified by asserting `db` is still open inside `on_drain` and closed after `stop()`).
    - `upgrade_self` against a running service sends `"shutdown"`, waits until `ping` raises `ServiceUnavailable` and socket is gone, runs `["uv", "tool", "install", "--force", "--reinstall", target]` via fake `ProcessExec`, and restarts via `ping(ensure_started=True)`; also covers already-stopped (`was_running=False`), drain timeout error, and non-zero installer exit error.
    - `clutch.__main__.main(["self", "upgrade", "--from", "0.8.0"], ...)` with fake `ServiceClient` and fake `ProcessExec` prints valid JSON and exits 0; installer failure exits 2 with stderr message.
- Create `tests/integration/test_multi_project_parallel_e2e.py` (using `tmp_path`, never `/tmp`):
  - Initializes 3 real git repos under `tmp_path` (`proj-a`, `proj-b`, and `clutch-dev` seeded with `clutch/__init__.py` and `pyproject.toml`) and a real `StateDB`, registers all 3 projects with check profiles, and seeds:
    - `proj-a:base-api` (creates `api.py`)
    - `proj-b:independent` (creates `ui.py`)
    - `proj-b:consumer` with `depends_on=["proj-a:base-api"]` (creates `consumer.py`, ticket markdown declares `## Depends on` `- proj-a:base-api`)
    - `clutch-dev:branch-change` (updates `clutch/__init__.py`)
  - Runs `UnifiedServe(max_runs=3, ...)`:
    1. Uses an `asyncio.Event` barrier in `implement_fn` to prove `proj-a:base-api` and `proj-b:independent` run concurrently while `proj-b:consumer` has NOT yet been authored (`db.get_ticket` returns `None`).
    2. Once `proj-a:base-api` squash-merges onto `proj-a` `main`, verifies `proj-b:consumer` is authored with cross-project `Depends on: proj-a:base-api`, executes, and squash-merges onto `proj-b` `main`.
    3. Verifies `clutch-dev:branch-change` edits `clutch/__init__.py` and squash-merges onto `clutch-dev` `main` with zero implicit self-upgrade or service restart.
    4. Asserts all 3 repos have clean `git status --porcelain`, zero `tickets/` files, expected squash-merge commit trailers, and all 4 rows `merged` in `StateDB`.
- `tests/integration/conftest.py`:
  - Add `"test_multi_project_parallel_e2e.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Modifying legacy `clutch/serve.py` or `clutch/mergequeue.py` (v1 file-based serve stays untouched).
- Cross-project `clutch_roadmap_fold`, MCP `InitializeResult.instructions`, global Antigravity bootstrap rule, and dashboard UI updates (covered by `docs/roadmap.md` rows 242–244).
- Adding MCP tools to `clutch/mcp.py::TOOLS`.
- Modifying `test-gate.toml` or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/unified_serve.py
- clutch/pipeline.py
- clutch/tickets.py
- clutch/service.py
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_multi_project_parallel_serve.py
- tests/integration/test_multi_project_parallel_e2e.py
- tests/integration/conftest.py

## Acceptance criteria
1. `UnifiedServe` isolates per-project host commands through `host_command_locks[project_id]` and per-project merges through `ProjectMergeQueue` (`merge_queues[project_id]`): two concurrent tickets in the same project serialize `exec_.run` and FIFO merges (never overlapping), while two distinct projects run `exec_.run` and merge concurrently (not blocked by each other); `merge_squash` skips post-rebase checks when `HEAD == base_sha`, runs them under `host_command_lock` when `HEAD != base_sha`, and raises `PipelineError` without merging when they fail, checked by `./dev.py test tests/unit/test_multi_project_parallel_serve.py`.
2. Cross-project `<project>:<stem>` `Depends on` works end-to-end across in-memory linting (`tickets.lint_memory` accepts valid `proj-a:base-api` in `known_stems` and rejects unknown/malformed/cyclic refs rather than rejecting all colon-qualified refs), `pipeline._inventory` (exposes cross-project `<slug>:<stem>` keys and cycle graphs), and `UnifiedServe` (holds a dependent Project B row unauthored and undispatched until `proj-a:base-api` merges), checked by `./dev.py test tests/unit/test_multi_project_parallel_serve.py`.
3. `StateService.stop()` awaits `on_drain` before closing `StateDB`, `clutch/service.py::upgrade_self` drains a running service, runs `uv tool install --force --reinstall <target>` through `ProcessExec`, restarts the service with `ping(ensure_started=True)`, and refuses missing local paths, drain timeouts, and non-zero installer exits with `ServiceError`; `clutch self upgrade --from <source>` parses, dispatches with exit 0 on success and exit 2 on failure, and matches all CLI help and command-doc pins (`test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_help.py`), checked by `./dev.py test tests/unit/test_multi_project_parallel_serve.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/integration/test_help.py`.
4. Unit coverage of `clutch/unified_serve.py`, `clutch/pipeline.py`, and `clutch/service.py` under in-memory fakes is at least 90% (satisfying `[coverage] default = 90` in `test-gate.toml` without lowering any floor), existing unit tests `tests/unit/test_unified_serve.py`, `tests/unit/test_fileless_pipeline.py`, and `tests/unit/test_service.py` pass unchanged, and `tests/integration/test_engine_text_verbs.py` passes with zero `dev.py` references under `clutch/`, checked by `./dev.py test tests/unit/test_multi_project_parallel_serve.py tests/unit/test_unified_serve.py tests/unit/test_fileless_pipeline.py tests/unit/test_service.py --cov=clutch.unified_serve --cov=clutch.pipeline --cov=clutch.service --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.
5. Over 3 real git repositories under `tmp_path` (`proj-a`, `proj-b`, and `clutch-dev` containing `clutch/__init__.py` and `pyproject.toml`) and a real `StateDB`, `UnifiedServe` runs `proj-a:base-api` and `proj-b:independent` concurrently, holds `proj-b:consumer` (`depends_on=["proj-a:base-api"]`) unauthored until `proj-a:base-api` merges and then authors/runs/merges it, merges `clutch-dev:branch-change` into `clutch-dev` `main` without triggering any implicit self-upgrade or service restart, leaves all 3 repos clean with zero `tickets/` files, and `tests/integration/test_disk_io_skip_list.py` passes unchanged, checked by `./dev.py test tests/integration/test_multi_project_parallel_e2e.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_multi_project_parallel_serve.py tests/unit/test_unified_serve.py tests/unit/test_fileless_pipeline.py tests/unit/test_service.py --cov=clutch.unified_serve --cov=clutch.pipeline --cov=clutch.service --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py
./dev.py test tests/integration/test_multi_project_parallel_e2e.py tests/integration/test_help.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Concurrent tickets in Project A and Project B serialize behind a single global `host_command_lock` or global `MergeQueue` instead of per-project locks/queues, or two tickets in the same project overlap in host commands or `main` merges.
- A Project B row or ticket declaring `proj-a:stem-a` in `Depends on` is authored or dispatched before `proj-a:stem-a` merges, or `tickets.lint_memory` rejects valid cross-project `<project>:<stem>` refs.
- Merging a ticket into a registered Clutch checkout (`clutch-dev`) triggers an implicit self-upgrade or service restart.
- `clutch self upgrade` calls raw `subprocess` instead of `ProcessExec`, closes DuckDB before awaiting `on_drain`, or fails any CLI help / `host-running.md` / `README.md` parity test.
- Any file under `clutch/` mentions `dev.py`, or unit coverage on `clutch/unified_serve.py`, `clutch/pipeline.py`, or `clutch/service.py` drops below 90%.
- Any test in `tests/unit/test_multi_project_parallel_serve.py` spawns a real subprocess, opens a real socket, or reads/writes outside `tmp_path`, or `tests/integration/test_multi_project_parallel_e2e.py` writes under `/tmp`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m
