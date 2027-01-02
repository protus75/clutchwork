"""Fileless ticket stages backed by the workspace state database."""

import inspect
import json
import re
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from clutch import panel, tickets
from clutch.artifacts import Finding
from clutch.box import DeclineReasonCode
from clutch.evidence.store import EvidenceStore
from clutch.git import Git, GitError, RebaseRefused
from clutch.providers import ENGINE_ENV_VARS, ProviderCallError, ReviewVendorOutcome, ReviewVendorReason, classify_review_vendor
from clutch.seams import ProcessExec
from clutch.statedb import StateDB


class PipelineError(Exception):
    def __init__(self, message: str, findings: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.findings = findings


class _Result(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Verdict(_Result):
    verdict: Literal["approve", "snag", "rma"]
    summary: str
    findings: list[dict[str, Any]] = []
    provider: str | None = None
    model: str | None = None
    raw_output: bytes = b""


class RequisitionResult(_Verdict):
    reason_code: DeclineReasonCode | None = None

    @model_validator(mode="after")
    def _check_reason(self) -> "RequisitionResult":
        if self.verdict == "approve" and self.reason_code is not None:
            raise ValueError("approve requires a null reason_code")
        if self.verdict == "rma" and self.reason_code is None:
            raise ValueError("rma requires a reason_code")
        return self


class ReviewResult(_Verdict):
    review_vendor: ReviewVendorOutcome | None = None
    review_vendor_reason: ReviewVendorReason | None = None

    @model_validator(mode="after")
    def _check_vendor(self) -> "ReviewResult":
        if (self.review_vendor == "same") != (self.review_vendor_reason is not None):
            raise ValueError("supply a review_vendor_reason exactly when review_vendor is same")
        return self


class WorkerHandoffPayload(_Result):
    outcome: Literal["ok", "already_satisfied", "premise_failed", "incomplete"]
    summary: str
    rejected_simpler_approach: str
    verification_ran: list[str] = []
    findings: list[dict[str, Any]] = []
    second_problems: list[str] = []
    provider: str | None = None
    model: str | None = None
    raw_output: bytes = b""


class DiagnosisResult(_Result):
    root_cause: str
    action: Literal["rework", "retry", "escalate"]
    summary: str
    lessons: list[str] = []
    raw_output: bytes = b""


class ReworkResult(_Result):
    ticket_text: str
    summary: str
    raw_output: bytes = b""


class AuthorReworkResult(_Result):
    action: Literal["update", "split", "escalate"]
    proposals: list[tuple[str, str]] = []
    summary: str = ""
    raw_output: bytes = b""


class PipelineOutcome(_Result):
    ticket_id: str
    stem: str
    state: Literal["merged", "already_satisfied", "snag", "rma", "escalated", "premise_failed", "incomplete"]
    attempts: int
    merged_sha: str | None = None
    summary: str = ""


def _member_stem(stem, member):
    if member is None:
        return stem
    if member < 0:
        raise ValueError("member must be non-negative")
    return f"{stem}-m{member}"


def worktree_dir(worktrees_root: Path, project_slug: str, stem: str, *, member: int | None = None) -> Path:
    return worktrees_root / project_slug / _member_stem(stem, member)


def branch_name(stem: str, *, member: int | None = None) -> str:
    return f"clutch/{_member_stem(stem, member)}"


def count_inserted_lines(diff: str) -> int:
    lines = diff.split("\n")
    if not any(line.startswith("@@ ") for line in lines):
        return sum(line.startswith("+") and not line.startswith("+++ ") for line in lines)
    count = 0
    in_hunk = False
    old_remaining = 0
    for line in lines:
        if line.startswith("@@ "):
            in_hunk = True
            header = re.match(r"@@ -\d+(?:,(\d+))?", line)
            old_remaining = int(header[1] or 1) if header else 0
        elif line.startswith("diff ") or (line.startswith("--- ") and not old_remaining):
            in_hunk = False
        elif in_hunk and line.startswith(("-", " ")):
            # A deletion can itself look like the next file's --- header.
            old_remaining = max(0, old_remaining - 1)
        elif in_hunk and line.startswith("+"):
            count += 1
    return count


def _validate_panel_size(size: int):
    if type(size) is not int or not 1 <= size <= 3:
        raise ValueError("implement_panel_size must be an integer from 1 to 3")


def squash_commit_message(project_slug: str, stem: str, goal: str, reviewed_sha: str, *, source_kind: str | None = None, source_row_id: int | None = None) -> str:
    key = f"{project_slug}:{stem}"
    title = goal.strip().partition("\n")[0].strip()
    message = f"clutch({key}): {title}\n\nClutch-Ticket: {key}\n"
    if source_kind in ("impromptu", "roadmap") and source_row_id is not None:
        message += f"Clutch-Row: {source_kind}#{source_row_id}\n"
    return message + f"Clutch-Reviewed-Sha: {reviewed_sha}\n"


def target_env(base_env: Mapping[str, str], check_profile: Mapping[str, Any]) -> dict[str, str]:
    return {k: v for k, v in base_env.items() if k not in ENGINE_ENV_VARS} | check_profile.get("env", {})


def check_fence_files(changed_files: Sequence[str], fence: Sequence[str]) -> list[dict[str, Any]]:
    return [
        dict(code="scope_fence", path=path, message="Forbidden ticket path or outside scope fence", paved_road="Remove this change from the branch")
        for path in changed_files
        if path.startswith("tickets/") or not tickets.in_fence(path, fence)
    ]


def revision_spec(text: str, ticket: tickets.Ticket, findings: Sequence[Finding], requisition: Mapping[str, Any] | None) -> tuple[dict, list[str], dict]:
    spec = dict(
        markdown=text,
        goal=ticket.sections["Goal / Why"],
        depends=list(ticket.depends),
        runs_before=list(ticket.runs_before),
        context=list(ticket.context),
        on_demand=list(ticket.on_demand),
        verification=[list(argv) for argv in ticket.verification],
        lint_findings=[f.model_dump() for f in findings],
        requisition=requisition,
    )
    return spec, list(ticket.scope_fence), {"markdown": ticket.sections.get("Boundary contract", "")}


def _expect(value, expected):
    if not isinstance(value, expected):
        raise PipelineError(f"Expected {expected.__name__} from callback")
    return value


def _payload(result, evidence):
    return dict(result.model_dump(exclude={"raw_output"}), evidence_ref=evidence.put_blob(result.raw_output) if evidence is not None else None)


def _inventory(db, project_id):
    projects = {p["id"]: p["slug"] for p in db.list_projects()}
    current_slug = projects[project_id]
    known_stems = []
    depends, before = {}, {}
    for row in db.list_tickets():
        slug = projects[row["project_id"]]
        key = f"{slug}:{row['stem']}"
        if row["project_id"] == project_id:
            known_stems.append(row["stem"])
        known_stems.append(key)
        spec = db.get_ticket_revision(ticket_id=row["ticket_id"], rev=row["current_rev"])["spec"]
        depends[key] = [tickets._qualify_ref(ref, slug) for ref in spec.get("depends", ())]
        before[key] = [tickets._qualify_ref(ref, slug) for ref in spec.get("runs_before", ())]
    return dict(known_stems=known_stems, graphs=(depends, before), project_slug=current_slug)


def _format_retry_findings(findings: Sequence[Finding | Mapping[str, Any]]) -> str:
    lines = []
    for item in findings:
        data = item.model_dump() if isinstance(item, Finding) else dict(item)
        code = data.get("code") or "finding"
        path = data.get("path")
        message = data.get("message") or ""
        road = data.get("paved_road")
        prefix = f"[{code}] {path}: " if path else f"[{code}] "
        suffix = f" (paved road: {road})" if road else ""
        lines.append(f"- {prefix}{message}{suffix}")
    return "\n".join(lines) if lines else "none"


def _accepts_kwarg(fn, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except TypeError, ValueError:
        return False
    return any(p.kind is inspect.Parameter.VAR_KEYWORD or p.name == name for p in params)


async def _call_author(author_fn, base_kwargs: dict[str, Any], *, retry_findings: str, previous_reply: str | None, escalated: bool) -> str:
    kwargs = dict(base_kwargs)
    if _accepts_kwarg(author_fn, "retry_findings"):
        kwargs["retry_findings"] = retry_findings
    if _accepts_kwarg(author_fn, "previous_reply"):
        kwargs["previous_reply"] = previous_reply if previous_reply is not None else "none"
    if _accepts_kwarg(author_fn, "escalated"):
        kwargs["escalated"] = escalated
    return _expect(await author_fn(**kwargs), str)


async def author_and_review(
    *,
    db: StateDB,
    git: Git,
    project_id,
    stem,
    source_kind="impromptu",
    source_row_id=None,
    author_fn,
    review_fn,
    state: str | None = None,
    evidence: EvidenceStore | None = None,
    max_repairs: int = 3,
    escalated_author_fn=None,
    rework_fn=None,
    initial_findings: Sequence[Finding | Mapping[str, Any]] = (),
    initial_reply: str | None = None,
) -> dict:
    project = db.get_project(project_id=project_id)
    repo = Path(project["root_path"])
    base_sha = await git.rev_parse(repo, project["default_branch"])
    inventory = _inventory(db, project_id)
    args = dict(project=project, stem=stem, base_sha=base_sha)
    author_kwargs = dict(**args, source_kind=source_kind, source_row_id=source_row_id, sibling_stems=[s for s in inventory["known_stems"] if ":" not in s])

    async def evaluate(candidate_stem: str, candidate_text: str):
        candidate_draft, candidate_findings = tickets.lint_memory(candidate_stem, candidate_text, repo, **inventory)
        candidate_req = None
        if candidate_draft is not None and not candidate_findings:
            candidate_req = _payload(_expect(await review_fn(project=project, stem=candidate_stem, base_sha=base_sha, ticket_text=candidate_text), RequisitionResult), evidence)
        return candidate_draft, candidate_findings, candidate_req

    retry_text = _format_retry_findings(initial_findings)
    previous_reply = initial_reply
    last_findings: list[dict[str, Any]] = [f.model_dump() if isinstance(f, Finding) else dict(f) for f in initial_findings]
    text = ""
    draft = None
    findings: list[Finding] = []
    requisition: dict[str, Any] | None = None

    for _ in range(1 + max(0, max_repairs)):
        text = await _call_author(author_fn, author_kwargs, retry_findings=retry_text, previous_reply=previous_reply, escalated=False)
        draft, findings, requisition = await evaluate(stem, text)
        if draft is not None and not findings and requisition is not None and requisition["verdict"] in ("approve", "rma"):
            break
        raw = [f.model_dump() for f in findings] if findings else list(requisition["findings"]) if requisition else []
        last_findings = raw
        retry_text = _format_retry_findings(raw)
        previous_reply = text

    needs_recovery = draft is None or bool(findings) or (requisition is not None and requisition["verdict"] == "snag")
    if needs_recovery and (escalated_author_fn is not None or _accepts_kwarg(author_fn, "escalated")):
        fn = escalated_author_fn or author_fn
        esc_text = await _call_author(fn, author_kwargs, retry_findings=retry_text, previous_reply=previous_reply, escalated=True)
        esc_draft, esc_findings, esc_req = await evaluate(stem, esc_text)
        if esc_draft is not None or draft is None:
            text, draft, findings, requisition = esc_text, esc_draft, esc_findings, esc_req
            raw = [f.model_dump() for f in findings] if findings else list(requisition["findings"]) if requisition else []
            if raw:
                last_findings = raw
            needs_recovery = draft is None or bool(findings) or (requisition is not None and requisition["verdict"] == "snag")

    if needs_recovery and draft is not None and rework_fn is not None:
        rework_result = await rework_fn(**args, ticket_text=text, findings=last_findings)
        if isinstance(rework_result, ReworkResult):
            rw_draft, rw_findings, rw_req = await evaluate(stem, rework_result.ticket_text)
            if rw_draft is not None:
                text, draft, findings, requisition = rework_result.ticket_text, rw_draft, rw_findings, rw_req
        elif isinstance(rework_result, AuthorReworkResult):
            if rework_result.action == "update" and rework_result.proposals:
                _, rw_text = rework_result.proposals[0]
                rw_draft, rw_findings, rw_req = await evaluate(stem, rw_text)
                if rw_draft is not None:
                    text, draft, findings, requisition = rw_text, rw_draft, rw_findings, rw_req
            elif rework_result.action == "split" and len(rework_result.proposals) >= 2:
                children = []
                for child_stem, child_text in rework_result.proposals:
                    child_draft, child_findings, child_req = await evaluate(child_stem, child_text)
                    if child_draft is None:
                        continue
                    child_spec, child_fence, child_boundary = revision_spec(child_text, child_draft, child_findings, child_req)
                    child_review = child_req["verdict"] if (child_req and not child_findings) else "snag"
                    children.append(
                        db.upsert_ticket(
                            project_id=project_id,
                            stem=child_stem,
                            source_kind=source_kind,
                            source_row_id=source_row_id,
                            base_sha=base_sha,
                            kind=child_draft.frontmatter.kind,
                            priority=child_draft.frontmatter.priority,
                            state=state or child_draft.frontmatter.state,
                            spec=child_spec,
                            fence=child_fence,
                            boundary=child_boundary,
                            review_status=child_review,
                        )
                    )
                if children:
                    return children[0]

    if draft is None:
        raise PipelineError("Malformed draft", [f.model_dump() for f in findings])
    spec, fence, boundary = revision_spec(text, draft, findings, requisition)
    return db.upsert_ticket(
        project_id=project_id,
        stem=stem,
        source_kind=source_kind,
        source_row_id=source_row_id,
        base_sha=base_sha,
        kind=draft.frontmatter.kind,
        priority=draft.frontmatter.priority,
        state=state or draft.frontmatter.state,
        spec=spec,
        fence=fence,
        boundary=boundary,
        review_status=requisition["verdict"] if (requisition and not findings) else "snag",
    )


def _current(db, ticket_id):
    ticket = db.get_ticket(ticket_id=ticket_id)
    return ticket, db.get_ticket_revision(ticket_id=ticket_id, rev=ticket["current_rev"])


def _read(db, ticket_id, attempt_no, stage):
    rows = db.list_stage_handoffs(ticket_id=ticket_id, attempt_no=attempt_no, stage=stage)
    if not rows:
        raise PipelineError(f"Missing {stage} handoff")
    return rows[0]["payload"]


def _record(db, ticket, attempt_no, worktree, branch_sha, stage, status, payload):
    db.record_handoff(
        ticket_id=ticket["ticket_id"], attempt_no=attempt_no, rev=ticket["current_rev"], worktree_path=str(worktree), branch_sha=branch_sha, stage=stage, status=status, rung="default", payload=payload
    )
    return payload


async def _cleanup_worktree(git, repo, worktree, branch):
    try:
        await git.worktree_remove(repo, worktree)
    except GitError:
        # A missing directory can still have a stale worktree registration.
        await git.worktree_prune(repo)
    try:
        await git.rev_parse(repo, f"refs/heads/{branch}")
    except GitError:
        pass
    else:
        await git.branch_delete(repo, branch)


async def run_implement(*, db: StateDB, git: Git, worktrees_root, ticket_id, attempt_no, implement_fn, evidence: EvidenceStore | None = None, member: int | None = None) -> dict:
    ticket, revision = _current(db, ticket_id)
    project = db.get_project(project_id=ticket["project_id"])
    repo = Path(project["root_path"])
    branch = branch_name(ticket["stem"], member=member)
    worktree = worktree_dir(worktrees_root, project["slug"], ticket["stem"], member=member)
    lessons = [lesson for row in db.list_stage_handoffs(ticket_id=ticket_id, stage="diagnosis") if row["attempt_no"] < attempt_no for lesson in row["payload"]["lessons"]]
    stage = "run_record" if member is None else f"run_record:m{member}"
    await _cleanup_worktree(git, repo, worktree, branch)
    await git.worktree_add(repo, worktree, branch, revision["base_sha"])
    context = [tickets.render_context(worktree, entry) for entry in revision["spec"]["context"]]
    result = await implement_fn(ticket=ticket, revision=revision, attempt_no=attempt_no, worktree=worktree, branch=branch, context=context, lessons=lessons)
    sha = await git.rev_parse(worktree, "HEAD")
    if result is None:
        return _read(db, ticket_id, attempt_no, stage)
    payload = _payload(_expect(result, WorkerHandoffPayload), evidence)
    status = "completed" if result.outcome in ("ok", "already_satisfied") else result.outcome
    return _record(db, ticket, attempt_no, worktree, sha, stage, status, payload)


CHECK_OUTPUT_TAIL_CHARS = 8000


async def _host_commands(profile, exec_, worktree, env, host_command_lock):
    commands = []
    # Workspace CheckProfile supplies one argv. Direct registrations can group multiple gates.
    gates = profile.get("gate_argv", [])
    if gates and isinstance(gates[0], str):
        gates = [gates]
    async with host_command_lock or nullcontext():
        for argv in [profile.get("test_argv"), *gates]:
            if argv:
                rc, out, err = await exec_.run(argv, cwd=worktree, env=target_env(env or {}, profile), timeout=None)
                entry = dict(argv=argv, rc=rc)
                if rc != 0:
                    if out:
                        entry["stdout"] = out[-CHECK_OUTPUT_TAIL_CHARS:]
                    if err:
                        entry["stderr"] = err[-CHECK_OUTPUT_TAIL_CHARS:]
                commands.append(entry)
    return commands


async def run_check(*, db: StateDB, git: Git, exec_: ProcessExec, ticket_id, attempt_no, worktree, env: Mapping[str, str] | None = None, host_command_lock=None, member: int | None = None) -> dict:
    ticket, revision = _current(db, ticket_id)
    profile = json.loads(db.get_project(project_id=ticket["project_id"])["check_profile_json"])
    sha = await git.rev_parse(worktree, "HEAD")
    files = await git.diff_names(worktree, revision["base_sha"], "HEAD")
    findings = check_fence_files(files, revision["fence"])
    suffix = "" if member is None else f":m{member}"
    record = _read(db, ticket_id, attempt_no, "run_record" + suffix)
    if record["outcome"] == "already_satisfied" and files:
        findings.append(dict(code="already_satisfied", message="already_satisfied requires an empty diff", paved_road="Reply ok for a branch with changes"))
    skipped = member is not None and record["outcome"] in ("premise_failed", "incomplete")
    commands = [] if skipped else await _host_commands(profile, exec_, worktree, env, host_command_lock)
    passed = not skipped and not findings and all(c["rc"] == 0 for c in commands)
    payload = dict(passed=passed, branch_sha=sha, changed_files=files, fence_findings=findings, commands=commands)
    if member is not None:
        payload.update(soft_findings=len(record.get("findings", ())), inserted_lines=count_inserted_lines(await git.diff(worktree, revision["base_sha"], "HEAD")))
    return _record(db, ticket, attempt_no, worktree, sha, "checks" + suffix, "ok" if passed else "snag", payload)


class BestOfNSelection(_Result):
    kept_index: int | None
    worktree: Path
    branch: str
    run_record: dict
    checks: dict
    terminal: Literal["premise_failed", "incomplete"] | None = None


async def run_implement_best_of_n(
    *, db: StateDB, git: Git, exec_: ProcessExec, worktrees_root, ticket_id, attempt_no, implement_fn, panel_size: int, evidence: EvidenceStore | None = None, env=None, host_command_lock=None
) -> BestOfNSelection:
    _validate_panel_size(panel_size)
    ticket, revision = _current(db, ticket_id)
    project = db.get_project(project_id=ticket["project_id"])
    repo = Path(project["root_path"])
    survivors = []
    candidates = []
    members = []
    dropped = []
    for index in range(panel_size):
        tree = worktree_dir(worktrees_root, project["slug"], ticket["stem"], member=index)
        branch = branch_name(ticket["stem"], member=index)
        stage = dict(db=db, git=git, ticket_id=ticket_id, attempt_no=attempt_no, member=index)
        try:
            record = await run_implement(**stage, worktrees_root=worktrees_root, implement_fn=implement_fn, evidence=evidence)
        except ProviderCallError as exc:
            dropped.append(panel.DroppedMember(index=index, failure_class=exc.failure_class or "unclassified"))
            await _cleanup_worktree(git, repo, tree, branch)
            continue
        checks = await run_check(**stage, exec_=exec_, worktree=tree, env=env, host_command_lock=host_command_lock)
        survivors.append((index, tree, branch, record, checks))
        members.append(panel.PanelMember(provider=record.get("provider") or "unknown", model=record.get("model") or "unknown", verdict=record["outcome"]))
        candidates.append(panel.Candidate(check_passed=checks["passed"], soft_findings=checks["soft_findings"], inserted_lines=checks["inserted_lines"]))

    kept, retired, facts = panel.best_of_n(candidates, members, dropped)
    if not survivors:
        _record(db, ticket, attempt_no, tree, revision["base_sha"], "panel_facts", "infra_error", facts.model_dump())
        raise PipelineError("All implement panel members dropped")
    for pos in retired:
        _, tree, branch, _, _ = survivors[pos]
        await _cleanup_worktree(git, repo, tree, branch)

    # Use the first failed handoff for diagnosis when there is no winner.
    index, tree, branch, record, checks = survivors[kept if kept is not None else 0]
    kept_index = index if kept is not None else None
    facts = facts.model_copy(update={"kept_index": kept_index})
    args = db, ticket, attempt_no, tree, checks["branch_sha"]
    status = "ok" if checks["passed"] else "snag"
    _record(*args, "panel_facts", status, facts.model_dump())
    _record(*args, "run_record", "completed" if record["outcome"] in ("ok", "already_satisfied") else record["outcome"], record)
    _record(*args, "checks", status, checks)
    outcomes = {m.verdict for m in members}
    terminal = record["outcome"] if outcomes in ({"premise_failed"}, {"incomplete"}) else None
    return BestOfNSelection(kept_index=kept_index, worktree=tree, branch=branch, run_record=record, checks=checks, terminal=terminal)


async def run_review(*, db: StateDB, git: Git, ticket_id, attempt_no, worktree, review_fn, evidence: EvidenceStore | None = None, review_candidates: Sequence[str] = ()) -> dict:
    ticket, revision = _current(db, ticket_id)
    record = _read(db, ticket_id, attempt_no, "run_record")
    checks = _read(db, ticket_id, attempt_no, "checks")
    sha = checks["branch_sha"]
    diff = await git.diff(worktree, revision["base_sha"], "HEAD")
    result = _expect(await review_fn(ticket=ticket, revision=revision, run_record=record, checks=checks, diff=diff, branch_sha=sha), ReviewResult)
    payload = dict(_payload(result, evidence), reviewed_sha=sha)
    implement_provider = record.get("provider")
    if isinstance(implement_provider, str) and implement_provider:
        if result.review_vendor is None and result.provider:
            fact = classify_review_vendor(review_candidates or (result.provider,), result.provider, implement_provider, provider_of=str)
            payload.update(review_vendor=fact.outcome, review_vendor_reason=fact.reason)
        if payload["review_vendor"] is not None:
            payload["implement_provider"] = implement_provider
    return _record(db, ticket, attempt_no, worktree, sha, "review", result.verdict, payload)


async def run_diagnose(*, db: StateDB, ticket_id, attempt_no, worktree, branch_sha, diagnose_fn, evidence: EvidenceStore | None = None) -> dict:
    ticket, revision = _current(db, ticket_id)
    rows = db.list_stage_handoffs(ticket_id=ticket_id, attempt_no=attempt_no)
    result = _expect(await diagnose_fn(ticket=ticket, revision=revision, handoffs=rows, worktree=worktree, branch_sha=branch_sha), DiagnosisResult)
    return _record(db, ticket, attempt_no, worktree, branch_sha, "diagnosis", result.action, _payload(result, evidence))


async def run_rework(*, db: StateDB, git: Git, ticket_id, attempt_no, worktree, branch_sha, rework_fn, evidence: EvidenceStore | None = None) -> dict:
    ticket, revision = _current(db, ticket_id)
    rows = db.list_stage_handoffs(ticket_id=ticket_id, attempt_no=attempt_no)
    diagnosis = _read(db, ticket_id, attempt_no, "diagnosis")
    result = _expect(await rework_fn(ticket=ticket, revision=revision, handoffs=rows, diagnosis=diagnosis, worktree=worktree, branch_sha=branch_sha), ReworkResult)
    payload = _payload(result, evidence)
    text = payload.pop("ticket_text")
    project = db.get_project(project_id=ticket["project_id"])
    draft, findings = tickets.lint_memory(ticket["stem"], text, Path(project["root_path"]), **_inventory(db, ticket["project_id"]))
    valid = draft is not None and not findings
    rev = ticket["current_rev"]
    if valid:
        spec, fence, boundary = revision_spec(text, draft, findings, None)
        updated = db.upsert_ticket(
            project_id=ticket["project_id"],
            stem=ticket["stem"],
            source_kind=ticket["source_kind"],
            source_row_id=ticket["source_row_id"],
            kind=draft.frontmatter.kind,
            priority=draft.frontmatter.priority,
            state=draft.frontmatter.state,
            base_sha=revision["base_sha"],
            spec=spec,
            fence=fence,
            boundary=boundary,
            expected_rev=rev,
        )
        rev = updated["current_rev"]
    payload.update(valid=valid, rev=rev, lint_findings=[f.model_dump() for f in findings])
    return _record(db, ticket, attempt_no, worktree, branch_sha, "rework", "ok" if valid else "snag", payload)


async def merge_squash(
    *, db: StateDB, git: Git, ticket_id, attempt_no, worktree, exec_: ProcessExec | None = None, env: Mapping[str, str] | None = None, host_command_lock=None, branch: str | None = None
) -> dict:
    ticket, revision = _current(db, ticket_id)
    project = db.get_project(project_id=ticket["project_id"])
    repo = Path(project["root_path"])
    branch = branch if branch is not None else branch_name(ticket["stem"])
    review = _read(db, ticket_id, attempt_no, "review")
    sha = await git.rev_parse(worktree, "HEAD")
    if review.get("verdict") != "approve" or review.get("reviewed_sha") != sha:
        raise PipelineError("Review must approve the current HEAD")
    files = await git.diff_names(worktree, revision["base_sha"], "HEAD")
    if findings := check_fence_files(files, revision["fence"]):
        raise PipelineError("Forbidden merge paths", findings)
    if exec_ is not None:
        head_before = await git.rev_parse(repo, project["default_branch"])
    try:
        await git.rebase(worktree, project["default_branch"])
    except RebaseRefused as exc:
        raise PipelineError("Rebase refused") from exc
    if exec_ is not None and head_before != revision["base_sha"]:
        commands = await _host_commands(json.loads(project["check_profile_json"]), exec_, worktree, env, host_command_lock)
        if any(command["rc"] for command in commands):
            raise PipelineError("Post-rebase checks failed")
    message = squash_commit_message(project["slug"], ticket["stem"], revision["spec"]["goal"], sha, source_kind=ticket["source_kind"], source_row_id=ticket["source_row_id"])
    merged = await git.merge_squash(repo, branch, message)
    await git.worktree_remove(repo, worktree)
    await git.branch_delete(repo, branch)
    return db.mark_ticket_merged(ticket_id=ticket_id, merged_sha=merged)


async def settle_already_satisfied(*, db: StateDB, git: Git, ticket_id, attempt_no, worktree, branch: str | None = None) -> dict:
    checks = _read(db, ticket_id, attempt_no, "checks")
    if checks.get("passed") is not True or checks.get("changed_files") != []:
        raise PipelineError("Settlement requires green checks on an empty diff")
    ticket = db.get_ticket(ticket_id=ticket_id)
    repo = Path(db.get_project(project_id=ticket["project_id"])["root_path"])
    await git.worktree_remove(repo, worktree)
    await git.branch_delete(repo, branch if branch is not None else branch_name(ticket["stem"]))
    return db.mark_ticket_already_satisfied(ticket_id=ticket_id)


async def run_fileless_ticket(
    *,
    db: StateDB,
    git: Git,
    exec_: ProcessExec,
    worktrees_root,
    project_id,
    stem,
    source_kind="impromptu",
    source_row_id=None,
    author_fn,
    req_review_fn,
    implement_fn,
    code_review_fn,
    review_candidates: Sequence[str] = (),
    diagnose_fn=None,
    rework_fn=None,
    evidence: EvidenceStore | None = None,
    env: Mapping[str, str] | None = None,
    max_attempts=2,
    implement_panel_size: int = 1,
) -> PipelineOutcome:
    _validate_panel_size(implement_panel_size)
    ticket = await author_and_review(
        db=db, git=git, project_id=project_id, stem=stem, source_kind=source_kind, source_row_id=source_row_id, author_fn=author_fn, review_fn=req_review_fn, evidence=evidence
    )
    return await execute_fileless_ticket(
        db=db,
        git=git,
        exec_=exec_,
        worktrees_root=worktrees_root,
        ticket_id=ticket["ticket_id"],
        implement_fn=implement_fn,
        code_review_fn=code_review_fn,
        review_candidates=review_candidates,
        diagnose_fn=diagnose_fn,
        rework_fn=rework_fn,
        evidence=evidence,
        env=env,
        max_attempts=max_attempts,
        implement_panel_size=implement_panel_size,
    )


async def execute_fileless_ticket(
    *,
    db: StateDB,
    git: Git,
    exec_: ProcessExec,
    worktrees_root,
    ticket_id,
    implement_fn,
    code_review_fn,
    review_candidates: Sequence[str] = (),
    diagnose_fn=None,
    rework_fn=None,
    evidence: EvidenceStore | None = None,
    env: Mapping[str, str] | None = None,
    max_attempts=2,
    implement_panel_size: int = 1,
    host_command_lock=None,
    merge_fn=None,
) -> PipelineOutcome:
    _validate_panel_size(implement_panel_size)
    ticket, revision = _current(db, ticket_id)
    stem, project_id = ticket["stem"], ticket["project_id"]
    identity = dict(ticket_id=ticket_id, stem=stem)
    verdict = revision["review_status"]
    if verdict in ("snag", "rma"):
        return PipelineOutcome(**identity, state=verdict, attempts=0)
    if verdict != "approve":
        raise PipelineError("Revision must be approved before execution")
    worktree = worktree_dir(worktrees_root, db.get_project(project_id=project_id)["slug"], stem)
    for attempt in range(1, max_attempts + 1):
        stage = dict(db=db, ticket_id=ticket_id, attempt_no=attempt)
        outcome = dict(**identity, attempts=attempt)
        branch_args = {}
        if implement_panel_size > 1:
            selection = await run_implement_best_of_n(
                **stage,
                git=git,
                exec_=exec_,
                worktrees_root=worktrees_root,
                implement_fn=implement_fn,
                panel_size=implement_panel_size,
                evidence=evidence,
                env=env,
                host_command_lock=host_command_lock,
            )
            record, checks = selection.run_record, selection.checks
            if selection.terminal:
                return PipelineOutcome(**outcome, state=selection.terminal, summary=record["summary"])
            stage["worktree"] = selection.worktree
            branch_args["branch"] = selection.branch
        else:
            record = await run_implement(**stage, git=git, worktrees_root=worktrees_root, implement_fn=implement_fn, evidence=evidence)
            if record["outcome"] in ("premise_failed", "incomplete"):
                return PipelineOutcome(**outcome, state=record["outcome"], summary=record["summary"])
            stage["worktree"] = worktree
            checks = await run_check(**stage, git=git, exec_=exec_, env=env, host_command_lock=host_command_lock)
        if checks["passed"]:
            if record["outcome"] == "already_satisfied":
                await settle_already_satisfied(**stage, **branch_args, git=git)
                return PipelineOutcome(**outcome, state="already_satisfied", summary=record["summary"])
            review = await run_review(**stage, git=git, review_fn=code_review_fn, evidence=evidence, review_candidates=review_candidates)
            if review["verdict"] == "approve":
                if merge_fn is None:
                    merged = await merge_squash(**stage, **branch_args, git=git)
                else:
                    merged = await merge_fn(**stage, **branch_args, git=git, exec_=exec_, env=env, host_command_lock=host_command_lock)
                return PipelineOutcome(**outcome, state="merged", merged_sha=merged["merged_sha"], summary=review["summary"])
        if attempt == max_attempts or diagnose_fn is None:
            return PipelineOutcome(**outcome, state="escalated")
        stage.update(branch_sha=checks["branch_sha"], evidence=evidence)
        diagnosis = await run_diagnose(**stage, diagnose_fn=diagnose_fn)
        if diagnosis["action"] == "escalate" or (diagnosis["action"] == "rework" and rework_fn is None):
            return PipelineOutcome(**outcome, state="escalated", summary=diagnosis["summary"])
        if diagnosis["action"] == "rework":
            rework = await run_rework(**stage, git=git, rework_fn=rework_fn)
            if not rework["valid"]:
                return PipelineOutcome(**outcome, state="snag", summary=rework["summary"])
    return PipelineOutcome(**identity, state="escalated", attempts=0)
