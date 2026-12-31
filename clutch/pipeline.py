"""Fileless ticket stages backed by the workspace state database."""

import json
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from clutch import tickets
from clutch.artifacts import Finding
from clutch.box import DeclineReasonCode
from clutch.evidence.store import EvidenceStore
from clutch.git import Git, GitError, RebaseRefused
from clutch.providers import ENGINE_ENV_VARS, ReviewVendorOutcome, ReviewVendorReason, classify_review_vendor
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


class PipelineOutcome(_Result):
    ticket_id: str
    stem: str
    state: Literal["merged", "already_satisfied", "snag", "rma", "escalated", "premise_failed", "incomplete"]
    attempts: int
    merged_sha: str | None = None
    summary: str = ""


def worktree_dir(worktrees_root: Path, project_slug: str, stem: str) -> Path:
    return worktrees_root / project_slug / stem


def branch_name(stem: str) -> str:
    return f"clutch/{stem}"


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


async def author_and_review(
    *, db: StateDB, git: Git, project_id, stem, source_kind="impromptu", source_row_id=None, author_fn, review_fn, state: str | None = None, evidence: EvidenceStore | None = None
) -> dict:
    project = db.get_project(project_id=project_id)
    repo = Path(project["root_path"])
    base_sha = await git.rev_parse(repo, project["default_branch"])
    inventory = _inventory(db, project_id)
    args = dict(project=project, stem=stem, base_sha=base_sha)
    text = _expect(await author_fn(**args, source_kind=source_kind, source_row_id=source_row_id, sibling_stems=[s for s in inventory["known_stems"] if ":" not in s]), str)
    draft, findings = tickets.lint_memory(stem, text, repo, **inventory)
    if draft is None:
        raise PipelineError("Malformed draft", [f.model_dump() for f in findings])
    requisition = None
    if not findings:
        requisition = _payload(_expect(await review_fn(**args, ticket_text=text), RequisitionResult), evidence)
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
        review_status=requisition["verdict"] if requisition else "snag",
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


async def run_implement(*, db: StateDB, git: Git, worktrees_root, ticket_id, attempt_no, implement_fn, evidence: EvidenceStore | None = None) -> dict:
    ticket, revision = _current(db, ticket_id)
    project = db.get_project(project_id=ticket["project_id"])
    repo = Path(project["root_path"])
    branch = branch_name(ticket["stem"])
    worktree = worktree_dir(worktrees_root, project["slug"], ticket["stem"])
    lessons = [lesson for row in db.list_stage_handoffs(ticket_id=ticket_id, stage="diagnosis") if row["attempt_no"] < attempt_no for lesson in row["payload"]["lessons"]]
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
    await git.worktree_add(repo, worktree, branch, revision["base_sha"])
    context = [tickets.render_context(worktree, entry) for entry in revision["spec"]["context"]]
    result = await implement_fn(ticket=ticket, revision=revision, attempt_no=attempt_no, worktree=worktree, branch=branch, context=context, lessons=lessons)
    sha = await git.rev_parse(worktree, "HEAD")
    if result is None:
        return _read(db, ticket_id, attempt_no, "run_record")
    payload = _payload(_expect(result, WorkerHandoffPayload), evidence)
    status = "completed" if result.outcome in ("ok", "already_satisfied") else result.outcome
    return _record(db, ticket, attempt_no, worktree, sha, "run_record", status, payload)


async def _host_commands(profile, exec_, worktree, env, host_command_lock):
    commands = []
    # Workspace CheckProfile supplies one argv. Direct registrations can group multiple gates.
    gates = profile.get("gate_argv", [])
    if gates and isinstance(gates[0], str):
        gates = [gates]
    async with host_command_lock or nullcontext():
        for argv in [profile.get("test_argv"), *gates]:
            if argv:
                rc, _, _ = await exec_.run(argv, cwd=worktree, env=target_env(env or {}, profile), timeout=None)
                commands.append(dict(argv=argv, rc=rc))
    return commands


async def run_check(*, db: StateDB, git: Git, exec_: ProcessExec, ticket_id, attempt_no, worktree, env: Mapping[str, str] | None = None, host_command_lock=None) -> dict:
    ticket, revision = _current(db, ticket_id)
    profile = json.loads(db.get_project(project_id=ticket["project_id"])["check_profile_json"])
    sha = await git.rev_parse(worktree, "HEAD")
    files = await git.diff_names(worktree, revision["base_sha"], "HEAD")
    findings = check_fence_files(files, revision["fence"])
    if _read(db, ticket_id, attempt_no, "run_record")["outcome"] == "already_satisfied" and files:
        findings.append(dict(code="already_satisfied", message="already_satisfied requires an empty diff", paved_road="Reply ok for a branch with changes"))
    commands = await _host_commands(profile, exec_, worktree, env, host_command_lock)
    passed = not findings and all(c["rc"] == 0 for c in commands)
    payload = dict(passed=passed, branch_sha=sha, changed_files=files, fence_findings=findings, commands=commands)
    return _record(db, ticket, attempt_no, worktree, sha, "checks", "ok" if passed else "snag", payload)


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


async def merge_squash(*, db: StateDB, git: Git, ticket_id, attempt_no, worktree, exec_: ProcessExec | None = None, env: Mapping[str, str] | None = None, host_command_lock=None) -> dict:
    ticket, revision = _current(db, ticket_id)
    project = db.get_project(project_id=ticket["project_id"])
    repo = Path(project["root_path"])
    branch = branch_name(ticket["stem"])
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


async def settle_already_satisfied(*, db: StateDB, git: Git, ticket_id, attempt_no, worktree) -> dict:
    checks = _read(db, ticket_id, attempt_no, "checks")
    if checks.get("passed") is not True or checks.get("changed_files") != []:
        raise PipelineError("Settlement requires green checks on an empty diff")
    ticket = db.get_ticket(ticket_id=ticket_id)
    repo = Path(db.get_project(project_id=ticket["project_id"])["root_path"])
    await git.worktree_remove(repo, worktree)
    await git.branch_delete(repo, branch_name(ticket["stem"]))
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
) -> PipelineOutcome:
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
    host_command_lock=None,
    merge_fn=None,
) -> PipelineOutcome:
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
        record = await run_implement(**stage, git=git, worktrees_root=worktrees_root, implement_fn=implement_fn, evidence=evidence)
        if record["outcome"] in ("premise_failed", "incomplete"):
            return PipelineOutcome(**outcome, state=record["outcome"], summary=record["summary"])
        stage["worktree"] = worktree
        checks = await run_check(**stage, git=git, exec_=exec_, env=env, host_command_lock=host_command_lock)
        if checks["passed"]:
            if record["outcome"] == "already_satisfied":
                await settle_already_satisfied(**stage, git=git)
                return PipelineOutcome(**outcome, state="already_satisfied", summary=record["summary"])
            review = await run_review(**stage, git=git, review_fn=code_review_fn, evidence=evidence, review_candidates=review_candidates)
            if review["verdict"] == "approve":
                if merge_fn is None:
                    merged = await merge_squash(**stage, git=git)
                else:
                    merged = await merge_fn(**stage, git=git, exec_=exec_, env=env, host_command_lock=host_command_lock)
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
