"""Bounded fileless authoring and dispatch over the workspace queues."""

import asyncio
import json
import os
import re
from collections import defaultdict, deque
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from clutch import pipeline, tickets
from clutch.artifacts import DiagnosisReply, ReviewVerdict
from clutch.author import AuthorReply
from clutch.config import Candidate, ConfigError, Route, load_config
from clutch.driver import unwrap_fence
from clutch.evidence.store import EvidenceStore
from clutch.git import Git
from clutch.llm import TIERS, LLMRequest
from clutch.providers import ENGINE_ENV_VARS, ProviderLLM, ProviderSession, ProviderSetupError
from clutch.redact import Redactor, secret_names
from clutch.requisition import FIRST_REVIEW, RequisitionReply
from clutch.rework import ReworkReply
from clutch.runner import SPECS_DIR, call_timeout
from clutch.seams import LocalFileSystem, ProcessExec, SubprocessExec
from clutch.specs import RenderOverBound, load_spec, render
from clutch.stages import ImplementReply
from clutch.statedb import StateDB
from clutch.workspace import WorkspaceConfig, load_workspace, select_review_provider, write_view

SETTLED_STATES = frozenset({"merged", "already_satisfied"})
Key = tuple[str, str]
Row = Mapping[str, Any]
SharedPaths = Mapping[str, Sequence[str]] | Sequence[str]


class QueueItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    queue: Literal["impromptu", "roadmap"]
    row_id: int
    project_id: str
    project_slug: str
    stem: str
    priority: str
    depends_on: tuple[str, ...] = ()
    runs_before: tuple[str, ...] = ()
    milestone: str | None = None
    content: str = ""
    target_paths: tuple[str, ...] = ()


class DispatchCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ticket_id: str
    project_id: str
    project_slug: str
    stem: str
    queue: Literal["impromptu", "roadmap"]
    tier: int
    priority: str
    row_id: int
    fence: tuple[str, ...] = ()
    runs_before: tuple[str, ...] = ()


class ServeStepSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    authored: list[str] = []
    refreshed: list[str] = []
    dispatched: list[str] = []
    completed: list[pipeline.PipelineOutcome] = []
    author_ahead_effective: int = 3
    drift_backoff: bool = False


def normalize_ref(project_slug: str, ref: str) -> Key:
    project, _, stem = ref.rpartition(":")
    return project or project_slug, stem


def context_paths(entries: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(entry.partition("::")[0].partition("#")[0] for entry in entries))


def extract_target_paths(content: str) -> list[str]:
    paths = []
    for token in re.findall(r"`[^`]+`|[^\s`]+", content):
        path = context_paths([token.rstrip("`.,:;!?()[]{}<>\"'").lstrip("`([{<>\"'")])[0].removeprefix("./")
        if not path or path.startswith("/") or ".." in path.split("/") or "://" in path:
            continue
        if "/" in path or path.endswith((".py", ".md", ".toml", ".yaml", ".yml", ".json", ".ts", ".js", ".css", ".html")):
            paths.append(path)
    return list(dict.fromkeys(paths))


def paths_overlap(paths_a: Sequence[str], paths_b: Sequence[str], shared_paths: Sequence[str] = ()) -> bool:
    return any(tickets.in_fence(x, [y]) and not tickets.in_fence(x, shared_paths) for a, b in ((paths_a, paths_b), (paths_b, paths_a)) for x in a for y in b)


def revision_touched_by_diff(revision: Row, changed_files: Sequence[str]) -> bool:
    return paths_overlap(changed_files, [*revision["fence"], *context_paths(revision["spec"].get("context", ()))])


def current_milestone(roadmap_rows: Sequence[Row]) -> str | None:
    return next((row["milestone"] for row in sorted(roadmap_rows, key=lambda r: r["row_id"]) if row["state"] not in SETTLED_STATES), None)


def row_chain_length(key: Key, unsettled: Mapping[Key, Row]) -> int:
    edges = defaultdict(set)
    for source, row in unsettled.items():
        for ref in row.get("depends_on", ()):
            edges[normalize_ref(source[0], ref)].add(source)
        edges[source].update(normalize_ref(source[0], ref) for ref in row.get("runs_before", ()))
    seen = {key}
    pending = [key]
    while pending:
        for target in edges[pending.pop()]:
            if target in unsettled and target not in seen:
                seen.add(target)
                pending.append(target)
    return len(seen) - 1


def _tier(item, tier0_keys):
    if (item.project_slug, item.stem) in tier0_keys:
        return 0
    return 1 if item.queue == "impromptu" else 2


def order_candidates(items: Sequence[QueueItem], unsettled_roadmap: Mapping[Key, Row], *, tier0_keys: Collection[Key] = ()) -> list[QueueItem]:
    ordered = []
    for tier in range(3):
        remaining = [item for item in items if _tier(item, tier0_keys) == tier]
        remaining.sort(key=lambda item: (tickets.PRIORITIES.index(item.priority), -row_chain_length((item.project_slug, item.stem), unsettled_roadmap) if tier == 2 else 0, item.row_id))
        while remaining:
            named = {normalize_ref(i.project_slug, ref) for i in remaining for ref in i.runs_before}
            first = next((i for i in remaining if (i.project_slug, i.stem) not in named), remaining[0])
            remaining.remove(first)
            ordered.append(first)
    return ordered


def _shared(paths, project_id):
    return paths.get(project_id, ()) if isinstance(paths, Mapping) else paths


def select_dispatch(ordered: Sequence[DispatchCandidate], flying: Sequence[DispatchCandidate], free_slots: int, shared_paths: SharedPaths = ()) -> list[DispatchCandidate]:
    occupied = defaultdict(list)
    for active in flying:
        occupied[active.project_id].extend(active.fence)
    selected = []
    for item in sorted(ordered, key=lambda i: i.tier):
        if len(selected) >= free_slots:
            break
        fences = occupied[item.project_id]
        if not paths_overlap(item.fence, fences, _shared(shared_paths, item.project_id)):
            selected.append(item)
        elif item.tier > 1:
            continue
        # Even a blocked urgent ticket reserves its fence against backfill.
        fences.extend(item.fence)
    return selected


class ProjectMergeQueue:
    def __init__(self, project_id: str, merge_fn=pipeline.merge_squash):
        self.project_id = project_id
        self.merge_fn = merge_fn
        self.pending = deque()
        self.worker = None

    async def submit(self, **kwargs) -> dict:
        future = asyncio.get_running_loop().create_future()
        self.pending.append((kwargs, future))
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self._run())
        return await asyncio.shield(future)

    async def _run(self):
        while self.pending:
            kwargs, future = self.pending.popleft()
            try:
                future.set_result(await self.merge_fn(**kwargs))
            except Exception as exc:
                future.set_exception(exc)

    async def drain(self) -> None:
        while self.worker and not self.worker.done():
            await asyncio.shield(self.worker)


class UnifiedServe:
    workspace_dir: Path | None = None

    def __init__(
        self,
        *,
        db: StateDB,
        git: Git,
        exec_: ProcessExec,
        worktrees_root: Path,
        author_fn,
        req_review_fn,
        implement_fn,
        code_review_fn,
        diagnose_fn=None,
        rework_fn=None,
        refresh_rework_fn=None,
        author_rework_fn=None,
        evidence: EvidenceStore | None = None,
        env: Mapping[str, str] | None = None,
        max_runs: int = 2,
        author_ahead: int = 3,
        max_author_repairs: int = 3,
        shared_paths: SharedPaths = (),
        tier0_fn: Callable[[], Collection[Key]] = lambda: (),
        target_paths_fn: Callable[[Row], Sequence[str]] | None = None,
        max_attempts: int = 2,
        implement_panel_size: int = 1,
        poll_interval: float = 0.05,
    ):
        pipeline._validate_panel_size(implement_panel_size)
        self.db = db
        self.git = git
        self.author_fn = author_fn
        self.req_review_fn = req_review_fn
        self.refresh_rework_fn = refresh_rework_fn
        self.author_rework_fn = author_rework_fn
        self.max_author_repairs = max_author_repairs
        self.evidence = evidence
        self.execution = dict(
            db=db,
            git=git,
            exec_=exec_,
            worktrees_root=worktrees_root,
            implement_fn=implement_fn,
            code_review_fn=code_review_fn,
            diagnose_fn=diagnose_fn,
            rework_fn=rework_fn,
            evidence=evidence,
            env=env,
            max_attempts=max_attempts,
            implement_panel_size=implement_panel_size,
        )
        self.max_runs = max_runs
        self.author_ahead = author_ahead
        self.shared_paths = shared_paths
        self.tier0_fn = tier0_fn
        self.target_paths_fn = target_paths_fn or (lambda row: extract_target_paths(row["content"]))
        self.poll_interval = poll_interval
        self.drift_backoff = False
        self.failed_authors: set[Key] = set()
        self.recovered_snags: set[Key] = set()
        self.flying: dict[str, asyncio.Task[pipeline.PipelineOutcome]] = {}
        self.active: dict[str, DispatchCandidate] = {}

        self.host_command_locks: dict[str, asyncio.Lock] = {}
        self.merge_queues: dict[str, ProjectMergeQueue] = {}

    def host_command_lock(self, project_id: str) -> asyncio.Lock:
        if project_id not in self.host_command_locks:
            self.host_command_locks[project_id] = asyncio.Lock()
        return self.host_command_locks[project_id]

    def merge_queue(self, project_id: str) -> ProjectMergeQueue:
        if project_id not in self.merge_queues:
            self.merge_queues[project_id] = ProjectMergeQueue(project_id)
        return self.merge_queues[project_id]

    @property
    def effective_author_ahead(self):
        return min(self.author_ahead, 2) if self.drift_backoff else self.author_ahead

    async def _mark_if_touched(self, revision, repo, head):
        if revision["review_status"] != "approve" or revision["base_sha"] == head:
            return False
        changed = await self.git.diff_names(repo, revision["base_sha"], head)
        if not revision_touched_by_diff(revision, changed):
            return False
        self.db.set_revision_review_status(ticket_id=revision["ticket_id"], rev=revision["rev"], review_status="needs_refresh")
        return True

    async def mark_stale_revisions(self, project_id: str) -> list[str]:
        project = self.db.get_project(project_id=project_id)
        repo = Path(project["root_path"])
        head = await self.git.rev_parse(repo, project["default_branch"])
        marked = []
        for ticket in self.db.list_tickets(project_id=project_id, state="confirmed"):
            tid = ticket["ticket_id"]
            if tid not in self.flying and await self._mark_if_touched(self.db.get_ticket_revision(ticket_id=tid), repo, head):
                marked.append(tid)
        return marked

    async def refresh_revision(self, ticket_id: str) -> bool:
        ticket, revision = pipeline._current(self.db, ticket_id)
        pid, stem = ticket["project_id"], ticket["stem"]
        project = self.db.get_project(project_id=pid)
        repo = Path(project["root_path"])
        head = await self.git.rev_parse(repo, project["default_branch"])
        if revision["review_status"] not in ("needs_refresh", "stale_plan"):
            if not await self._mark_if_touched(revision, repo, head):
                return revision["review_status"] == "approve"
            revision = self.db.get_ticket_revision(ticket_id=ticket_id)
        text = revision["spec"]["markdown"]
        for attempt in range(2):
            draft, findings = tickets.lint_memory(stem, text, repo, **pipeline._inventory(self.db, pid))
            result = None
            if draft and not findings:
                result = await self.req_review_fn(project=project, stem=stem, base_sha=head, ticket_text=text)
                if result.verdict == "approve":
                    spec, fence, boundary = pipeline.revision_spec(text, draft, findings, pipeline._payload(result, self.evidence))
                    self.db.upsert_ticket(
                        project_id=pid,
                        stem=stem,
                        source_kind=ticket["source_kind"],
                        source_row_id=ticket["source_row_id"],
                        kind=draft.frontmatter.kind,
                        priority=draft.frontmatter.priority,
                        state="confirmed",
                        base_sha=head,
                        spec=spec,
                        fence=fence,
                        boundary=boundary,
                        review_status="approve",
                        expected_rev=ticket["current_rev"],
                    )
                    return True
            if attempt or self.refresh_rework_fn is None:
                break
            repair = await self.refresh_rework_fn(project=project, ticket=ticket, revision=revision, base_sha=head, findings=result.findings if result else [f.model_dump() for f in findings])
            text = repair.ticket_text
        verdict = result.verdict if result else "snag"
        self.db.set_revision_review_status(ticket_id=ticket_id, rev=ticket["current_rev"], review_status=verdict)
        self.db.set_ticket_state(ticket_id=ticket_id, state=verdict)
        if verdict == "snag":
            self.recovered_snags.add((project["slug"], ticket["stem"]))
        return False

    def _frontier(self):
        projects = {p["id"]: p for p in self.db.list_projects()}
        queues = {"impromptu": self.db.list_impromptu_rows(), "roadmap": self.db.list_roadmap_rows()}
        settled = {(r["project_slug"], r["stem"]) for rows in queues.values() for r in rows if r["state"] in SETTLED_STATES}
        existing = set()
        waiting = {}
        for ticket in self.db.list_tickets():
            project = projects[ticket["project_id"]]
            key = project["slug"], ticket["stem"]
            existing.add(key)
            if ticket["state"] in SETTLED_STATES:
                settled.add(key)
            tid = ticket["ticket_id"]
            if project["active"] and ticket["state"] == "confirmed" and tid not in self.flying:
                revision = self.db.get_ticket_revision(ticket_id=tid)
                if revision["review_status"] in ("approve", "needs_refresh", "stale_plan"):
                    waiting[key] = revision
        roadmap = {(r["project_slug"], r["stem"]): r for r in queues["roadmap"] if projects[r["project_id"]]["active"] and (r["project_slug"], r["stem"]) not in settled}
        milestone = current_milestone(list(roadmap.values()))
        items = []
        for queue, rows in queues.items():
            for row in rows:
                key = row["project_slug"], row["stem"]
                if key in settled or not projects[row["project_id"]]["active"] or (queue == "roadmap" and row["milestone"] != milestone):
                    continue
                if any(normalize_ref(key[0], ref) not in settled for ref in row["depends_on"]):
                    continue
                items.append(QueueItem(queue=queue, target_paths=self.target_paths_fn(row), **{k: v for k, v in row.items() if k in QueueItem.model_fields}))
        urgent = self.tier0_fn()
        return order_candidates(items, roadmap, tier0_keys=urgent), urgent, existing, waiting, settled

    async def author_frontier(self) -> list[str]:
        items, _, existing, waiting, _ = self._frontier()
        slots = self.effective_author_ahead - len(waiting)
        occupied = defaultdict(list)
        for active in self.active.values():
            occupied[active.project_id].extend(active.fence)
        for revision in waiting.values():
            ticket = self.db.get_ticket(ticket_id=revision["ticket_id"])
            occupied[ticket["project_id"]].extend(revision["fence"])
        authored = []
        # Attempt one automated repair/recovery pass on previously parked snag tickets.
        projects = {p["id"]: p for p in self.db.list_projects()}
        for ticket in self.db.list_tickets():
            if slots <= 0:
                break
            project = projects.get(ticket["project_id"])
            if not project or not project["active"] or ticket["state"] != "snag":
                continue
            key = project["slug"], ticket["stem"]
            if key in self.recovered_snags or key in self.failed_authors:
                continue
            self.recovered_snags.add(key)
            prev_rev = self.db.get_ticket_revision(ticket_id=ticket["ticket_id"])
            prev_spec = prev_rev["spec"]
            prev_findings = prev_spec.get("lint_findings") or (prev_spec.get("requisition") or {}).get("findings") or []
            try:
                repaired = await pipeline.author_and_review(
                    db=self.db,
                    git=self.git,
                    project_id=ticket["project_id"],
                    stem=ticket["stem"],
                    source_kind=ticket["source_kind"],
                    source_row_id=ticket["source_row_id"],
                    author_fn=self.author_fn,
                    review_fn=self.req_review_fn,
                    evidence=self.evidence,
                    state="confirmed",
                    max_repairs=self.max_author_repairs,
                    rework_fn=self.author_rework_fn,
                    initial_findings=prev_findings,
                    initial_reply=prev_spec.get("markdown"),
                )
            except pipeline.PipelineError, RenderOverBound:
                self.failed_authors.add(key)
                continue
            tid = repaired["ticket_id"]
            revision = self.db.get_ticket_revision(ticket_id=tid)
            if revision["review_status"] in ("snag", "rma"):
                self.db.set_ticket_state(ticket_id=tid, state=revision["review_status"])
                if revision["review_status"] == "snag":
                    self.recovered_snags.add(key)
            else:
                authored.append(tid)
                occupied[repaired["project_id"]].extend(revision["fence"])
                slots -= 1

        for item in items:
            if slots <= 0:
                break
            key = item.project_slug, item.stem
            pid = item.project_id
            if key in existing or key in self.failed_authors or paths_overlap(item.target_paths, occupied[pid], _shared(self.shared_paths, pid)):
                continue
            try:
                ticket = await pipeline.author_and_review(
                    db=self.db,
                    git=self.git,
                    project_id=pid,
                    stem=item.stem,
                    source_kind=item.queue,
                    source_row_id=item.row_id,
                    author_fn=self.author_fn,
                    review_fn=self.req_review_fn,
                    evidence=self.evidence,
                    state="confirmed",
                    max_repairs=self.max_author_repairs,
                    rework_fn=self.author_rework_fn,
                )
            except pipeline.PipelineError, RenderOverBound:
                self.failed_authors.add(key)
                continue
            existing.add(key)
            tid = ticket["ticket_id"]
            authored.append(tid)
            revision = self.db.get_ticket_revision(ticket_id=tid)
            if revision["review_status"] in ("snag", "rma"):
                self.db.set_ticket_state(ticket_id=tid, state=revision["review_status"])
                if revision["review_status"] == "snag":
                    self.recovered_snags.add(key)
            else:
                occupied[pid].extend(revision["fence"])
                slots -= 1
        return authored

    async def _harvest(self):
        completed = []
        for tid, task in list(self.flying.items()):
            if not task.done():
                continue
            del self.flying[tid]
            item = self.active.pop(tid)
            try:
                outcome = task.result()
            except Exception as exc:
                attempts = self.db.list_attempts(ticket_id=tid)
                outcome = pipeline.PipelineOutcome(ticket_id=tid, stem=item.stem, state="escalated", attempts=len(attempts), summary=str(exc))
            completed.append(outcome)
            if outcome.state == "merged":
                if self.workspace_dir:
                    write_view(self.workspace_dir, "impromptu", self.db.list_impromptu_rows())
                    write_view(self.workspace_dir, "roadmap", self.db.list_roadmap_rows())
                await self.mark_stale_revisions(item.project_id)
            elif outcome.state not in SETTLED_STATES:
                self.db.set_ticket_state(ticket_id=tid, state=outcome.state)
                if outcome.state == "premise_failed":
                    self.drift_backoff = True
        return completed

    async def step(self) -> ServeStepSummary:
        completed = await self._harvest()
        authored = await self.author_frontier()
        items, urgent, _, waiting, settled = self._frontier()
        ready = []
        for item in items:
            revision = waiting.get((item.project_slug, item.stem))
            if revision and all(normalize_ref(item.project_slug, dep) in settled for dep in revision["spec"].get("depends", ())):
                ready.append(DispatchCandidate(ticket_id=revision["ticket_id"], tier=_tier(item, urgent), fence=revision["fence"], **item.model_dump(include=set(DispatchCandidate.model_fields))))
        dispatched = []
        refreshed = []
        slots = max(0, self.max_runs - len(self.flying))
        while selected := select_dispatch(ready, list(self.active.values()), slots - len(dispatched), self.shared_paths):
            candidate = selected[0]
            tid = candidate.ticket_id
            key = candidate.project_slug, candidate.stem
            if not await self.refresh_revision(tid):
                ready.remove(candidate)
                waiting.pop(key)
                continue
            revision = self.db.get_ticket_revision(ticket_id=tid)
            if revision["rev"] != waiting[key]["rev"]:
                refreshed.append(tid)
                if any(normalize_ref(candidate.project_slug, dep) not in settled for dep in revision["spec"].get("depends", ())):
                    ready.remove(candidate)
                    continue
                # A repair may have widened the original fence.
                updated = candidate.model_copy(update={"fence": tuple(revision["fence"])})
                ready[ready.index(candidate)] = updated
                waiting[key] = revision
                if updated.fence != candidate.fence:
                    continue
            ready.remove(candidate)
            self.active[tid] = candidate
            pid = candidate.project_id
            self.flying[tid] = asyncio.create_task(
                pipeline.execute_fileless_ticket(ticket_id=tid, host_command_lock=self.host_command_lock(pid), merge_fn=self.merge_queue(pid).submit, **self.execution)
            )
            dispatched.append(tid)
        if not self.flying and not waiting and not authored and not dispatched:
            self.drift_backoff = False
        return ServeStepSummary(
            authored=authored, refreshed=refreshed, dispatched=dispatched, completed=completed, author_ahead_effective=self.effective_author_ahead, drift_backoff=self.drift_backoff
        )

    async def run_until_idle(self, *, max_steps: int | None = None) -> list[pipeline.PipelineOutcome]:
        outcomes = []
        steps = 0
        while max_steps is None or steps < max_steps:
            summary = await self.step()
            steps += 1
            outcomes.extend(summary.completed)
            if self.flying:
                await asyncio.wait(self.flying.values(), return_when=asyncio.FIRST_COMPLETED)
            elif not (summary.authored or summary.refreshed):
                break
        return outcomes

    async def run(self, stop_event: asyncio.Event) -> list[pipeline.PipelineOutcome]:
        outcomes = []
        stop = asyncio.create_task(stop_event.wait())
        try:
            while not stop_event.is_set():
                outcomes.extend((await self.step()).completed)
                await asyncio.wait([stop, *self.flying.values()], timeout=self.poll_interval, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop.cancel()
            await asyncio.gather(stop, return_exceptions=True)
            if self.flying:
                await asyncio.wait(self.flying.values())
                outcomes.extend(await self._harvest())
            await asyncio.gather(*(queue.drain() for queue in self.merge_queues.values()))
        return outcomes


def build_unified_serve(
    db: StateDB,
    *,
    workspace_dir: Path | None = None,
    state_dir: Path | None = None,
    env=None,
    llm_factory=None,
    author_fn=None,
    req_review_fn=None,
    implement_fn=None,
    code_review_fn=None,
    diagnose_fn=None,
    rework_fn=None,
    refresh_rework_fn=None,
) -> UnifiedServe:
    """Compose the workspace loop. Provider configuration is only needed at the first model call."""
    workspace = load_workspace(workspace_dir) if workspace_dir and (workspace_dir / "workspace.yaml").exists() else WorkspaceConfig()
    state_dir = state_dir or db.path.parent
    env = {k: v for k, v in (os.environ if env is None else env).items() if k not in ENGINE_ENV_VARS}
    # Git runs before we know which provider keys are configured. Keep those out of host commands too.
    host_env = {
        k: v for k, v in env.items() if k in {"PATH", "HOME", "USER", "LANG", "TMPDIR", "GIT_CONFIG_NOSYSTEM", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"}
    }
    exec_ = SubprocessExec()
    git = Git(exec_, env=host_env, timeout=30)
    fs = LocalFileSystem()
    secrets = {}
    evidence = EvidenceStore(state_dir, fs, fs.read_bytes, fs.size, lambda text: Redactor(secrets).scrub(text))

    def provider(project, surface, tier, providers):
        repo = Path(project["root_path"])
        root = workspace_dir if workspace_dir and (workspace_dir / "config.yaml").is_file() else repo
        try:
            config = load_config(None, cwd=root).model_copy(update={"state_dir": state_dir})
        except ConfigError as exc:
            raise ProviderSetupError(str(exc)) from exc
        secrets.update({name: env[name] for name in secret_names(config) if name in env})
        if providers:
            unknown = set(providers) - {p.name for p in config.providers}
            if unknown:
                raise ProviderSetupError(f"Declare {sorted(unknown)} in {root / 'config.yaml'} or change provider_routes.{surface}")
            config.routing.insert(0, Route(tier=tier, surface=surface, candidates=[Candidate(provider=name) for name in providers]))
        session = ProviderSession(config, journal=None, clock=db.clock, sleep=asyncio.sleep, timers=None)
        return ProviderLLM(config, exec_=exec_, fs=fs, env=env, cwd=repo, timeout=call_timeout(config), session=session)

    async def call(surface, model, stem, *, project=None, record=None, worktree=None, implement_provider=None, escalated=False, **inputs):
        if project is None:
            project = db.get_project(project_id=record["project_id"])
        spec = load_spec((SPECS_DIR / f"{surface}.md").read_text())
        tier = TIERS[min(TIERS.index(spec.meta.tier) + 1, len(TIERS) - 1)] if escalated else spec.meta.tier
        route = workspace.provider_routes.get(surface, ())
        names = (route,) if isinstance(route, str) else tuple(route)
        if surface == "review":
            names = select_review_provider(workspace, implement_provider=implement_provider).ordered
        llm = (llm_factory or provider)(project=project, surface=surface, tier=tier, providers=names)
        prompt = render(spec, {key: inputs.get(key, "none") for key in spec.inputs})
        req = LLMRequest(surface=surface, rendered=prompt, tier=tier, effort=spec.meta.effort, subject=stem, worktree=worktree)
        result = await llm.call(req)
        return model.model_validate_json(unwrap_fence(result.text)), result

    def provenance(result):
        return dict(provider=result.provider, model=result.model, raw_output=result.text.encode())

    async def author(*, project, stem, source_kind, source_row_id, sibling_stems, retry_findings="none", previous_reply="none", escalated=False, **kwargs):
        rows = db.list_roadmap_rows if source_kind == "roadmap" else db.list_impromptu_rows
        row = next(r for r in rows(project=project["slug"]) if r["row_id"] == source_row_id)
        request = json.dumps(row, default=str)
        reply, _ = await call(
            "author",
            AuthorReply,
            stem,
            project=project,
            escalated=escalated,
            request=request,
            roadmap_row=request if source_kind == "roadmap" else "none",
            guide=(SPECS_DIR.parent / "docs" / "host-authoring.md").read_text(),
            skeletons="\n".join(f"{kind}:\n{tickets.template(kind)}" for kind in tickets.KINDS),
            open_tickets="\n".join(sibling_stems) or "none",
            retry_findings=retry_findings,
            previous_reply=previous_reply,
        )
        if reply.stem != stem or tickets.split_frontmatter(reply.ticket) is None:
            raise pipeline.PipelineError(f"Expected a ticket with frontmatter for {stem}")
        return tickets.stamp(tickets.stamp(reply.ticket, "source", "human"), "state", "confirmed")

    async def author_rework(*, project, stem, ticket_text, findings, **kwargs):
        reply, result = await call(
            "rework",
            ReworkReply,
            stem,
            project=project,
            ticket=ticket_text,
            findings=json.dumps(findings, default=str),
            supervise="none",
        )
        return pipeline.AuthorReworkResult(action=reply.action, proposals=[(p.stem, p.ticket) for p in reply.tickets], summary=reply.action, raw_output=result.text.encode())

    async def requisition(*, project, stem, ticket_text, **kwargs):
        repo = Path(project["root_path"])
        draft, _ = tickets.lint_memory(stem, ticket_text, repo, **pipeline._inventory(db, project["id"]))
        context = "\n\n".join(f"### {entry}\n{tickets.render_context(repo, entry)}" for entry in draft.context)
        try:
            reply, result = await call("requisition_review", RequisitionReply, stem, project=project, ticket=ticket_text, context=context, prior_review=FIRST_REVIEW)
        except RenderOverBound as exc:
            return pipeline.RequisitionResult(
                verdict="snag",
                summary=str(exc),
                findings=[
                    {
                        "code": "render_bound",
                        "message": str(exc),
                        "paved_road": "Slice large files in Context with line ranges or move them to On-demand so the rendered prompt stays under the bound",
                    }
                ],
            )
        return pipeline.RequisitionResult(**reply.model_dump(exclude={"dependents"}), **provenance(result))

    async def implement(*, ticket, revision, worktree, context, lessons, **kwargs):
        spec = revision["spec"]
        files = "\n\n".join(f"### {entry}\n{text}" for entry, text in zip(spec["context"], context, strict=True))
        reply, result = await call("implement", ImplementReply, ticket["stem"], record=ticket, worktree=worktree, ticket=spec["markdown"], context=files, retry_findings="\n".join(lessons) or "none")
        return pipeline.WorkerHandoffPayload(
            outcome=reply.outcome,
            summary=reply.summary,
            rejected_simpler_approach=reply.dead_ends,
            findings=[f.model_dump() for f in reply.findings],
            second_problems=[problem.summary for problem in reply.second_problems],
            **provenance(result),
        )

    async def review(*, ticket, revision, run_record, diff, **kwargs):
        reply, result = await call("review", ReviewVerdict, ticket["stem"], record=ticket, ticket=revision["spec"]["markdown"], diff=diff, implement_provider=run_record.get("provider"))
        return pipeline.ReviewResult(**reply.model_dump(), **provenance(result))

    async def diagnose(*, ticket, revision, handoffs, **kwargs):
        reply, result = await call("diagnose", DiagnosisReply, ticket["stem"], record=ticket, ticket=revision["spec"]["markdown"], harvest=json.dumps(handoffs, default=str))
        action = {"retry": "retry", "split": "rework"}.get(reply.verdict, "escalate")
        return pipeline.DiagnosisResult(root_cause=reply.lessons[0], action=action, summary="\n".join(reply.lessons), lessons=reply.lessons, raw_output=result.text.encode())

    async def rework(*, ticket, revision, findings=None, handoffs=None, diagnosis=None, **kwargs):
        reply, result = await call(
            "rework",
            ReworkReply,
            ticket["stem"],
            record=ticket,
            ticket=revision["spec"]["markdown"],
            findings=json.dumps(findings or handoffs, default=str),
            supervise=json.dumps(diagnosis) if diagnosis else "none",
        )
        if reply.action != "update" or reply.tickets[0].stem != ticket["stem"]:
            raise pipeline.PipelineError(f"Expected one update for {ticket['stem']}, got {reply.action}")
        return pipeline.ReworkResult(ticket_text=reply.tickets[0].ticket, summary=reply.action, raw_output=result.text.encode())

    loop = UnifiedServe(
        db=db,
        git=git,
        exec_=exec_,
        worktrees_root=state_dir / "worktrees",
        env=host_env,
        evidence=evidence,
        max_runs=workspace.max_runs,
        author_ahead=workspace.author_ahead,
        author_fn=author_fn or author,
        req_review_fn=req_review_fn or requisition,
        implement_fn=implement_fn or implement,
        code_review_fn=code_review_fn or review,
        diagnose_fn=diagnose_fn or diagnose,
        rework_fn=rework_fn or rework,
        refresh_rework_fn=refresh_rework_fn or rework,
        author_rework_fn=author_rework,
    )
    loop.workspace_dir = workspace_dir
    loop.execution["review_candidates"] = select_review_provider(workspace).ordered
    return loop
