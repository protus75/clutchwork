"""Read-only authored-ticket feasibility review."""

import difflib
import hashlib
import json
import re
from collections.abc import Mapping
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clutch import git as git_module
from clutch.artifacts import Artifact, Finding, NonBlank
from clutch.box import DeclineReasonCode
from clutch.driver import Driver, _StuckBudget, unwrap_fence
from clutch.journal import EventType
from clutch.llm import AgentTier, LLMRequest, LLMResult
from clutch.llmeffect import llm_call, scoped_seq
from clutch.policy import _path_overlap
from clutch.providers import ProviderCallError, ProviderDrought
from clutch.specs import RENDER_BOUND_CHARS, REQ_RENDER_HEADROOM, RenderOverBound, load_spec, render
from clutch.stages import implement_inputs
from clutch.tickets import Ticket, TicketInvalid, lint_findings, parse_ticket, validate_ticket

REQUISITION_STUCK_S = 600.0
FIRST_REVIEW = "first review: no earlier review recorded"


class Dependent(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    path: NonBlank
    status: Literal["fenced", "unaffected"]
    reason: NonBlank


class RequisitionReply(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    verdict: Literal["approve", "snag", "rma"]
    summary: NonBlank
    reason_code: DeclineReasonCode | None = None
    findings: list[Finding]
    dependents: list[Dependent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _findings_match_verdict(self) -> "RequisitionReply":
        if self.verdict == "approve" and self.reason_code is not None:
            raise ValueError("approve requires a null reason_code")
        if self.verdict == "rma" and self.reason_code is None:
            raise ValueError("rma requires a reason_code")
        if bool(self.findings) == (self.verdict == "approve"):
            raise ValueError("findings must be empty exactly for approve")
        return self


class RequisitionVerdict(Artifact):
    stem: NonBlank
    ticket_sha: NonBlank
    verdict: Literal["approve", "snag", "rma"]
    summary: NonBlank
    reason_code: DeclineReasonCode | None = None
    findings: list[Finding]
    render_chars: Annotated[int, Field(ge=0)]
    mechanical: str | None
    calls: int
    spec_version: NonBlank
    provider: str | None
    model: str | None
    input_identity: str | None = None


def input_identity(material: Mapping[str, object]) -> str:
    """Hash canonical JSON material, representing source bytes by their hex encoding."""

    def encode(value):
        if isinstance(value, bytes):
            return value.hex()
        if isinstance(value, Mapping):
            return {key: encode(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [encode(item) for item in value]
        return value

    return hashlib.sha256(json.dumps(encode(material), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


async def review_input_identity(repo, text, ticket, config, git, specs_dir, coverage_map, history, *, tier: AgentTier) -> str | None:
    """Gather the substantive inputs to a requisition review through their owners."""
    from clutch import providers
    from clutch.config import Config, snapshot_config
    from clutch.rework import settled_dependencies
    from clutch.tickets import render_context, stamp

    try:
        config = snapshot_config(config) if isinstance(config, Config) else config
        tree = []
        for path in sorted(await git.ls_files(repo)):
            if path.startswith("tickets/"):
                continue
            try:
                content = (repo / path).read_bytes()
            except FileNotFoundError:
                content = None
            tree.append((path, content))
        others = []
        for path in (repo / "tickets").glob("*/ticket.md"):
            try:
                others.append(parse_ticket(path.parent.name, path.read_text(), repo))
            except TicketInvalid, OSError, UnicodeError:
                continue
        route = providers._route(config, tier, "requisition_review", None)

        def served(entries):
            return [(entry.provider.name, entry.model) for entry in entries]

        material = {
            "ticket": stamp(text, "state", "identity"),
            "tree": tree,
            "context": [(entry, render_context(repo, entry).encode()) for entry in ticket.context],
            "coverage": coverage_map.read_bytes() if coverage_map is not None else None,
            "siblings": sibling_tickets_block(ticket, others, settled_dependencies(history)),
            "review_spec": (specs_dir / "requisition_review.md").read_bytes(),
            "implement_spec": (specs_dir / "implement.md").read_bytes(),
            "route": {
                "tier": tier,
                "candidates": served(providers.candidates(config, tier, "requisition_review")),
                "members": served(providers.panel_members(config, tier, "requisition_review")),
                "panel": (route.panel.size, route.panel.combine) if route.panel is not None and route.surface == "requisition_review" else None,
            },
        }
        return input_identity(material)
    except OSError, UnicodeError, ValueError, TypeError, AttributeError, git_module.GitError, providers.ProviderSetupError:
        return None


async def review_with_identity(driver, *, git, config, history, **review_kwargs) -> RequisitionVerdict:
    try:
        ticket = review_target(review_kwargs["repo"], review_kwargs["stem"], review_kwargs["text"])
    except TicketInvalid:
        return await review_ticket(driver, **review_kwargs)
    args = (review_kwargs["repo"], review_kwargs["text"], ticket, config, git, review_kwargs["specs_dir"], review_kwargs["coverage_map"], history)
    before = await review_input_identity(*args, tier=review_kwargs["tier"])
    verdict = await review_ticket(driver, **review_kwargs)
    if verdict.mechanical == "ticket lint":
        return verdict
    after = await review_input_identity(*args, tier=review_kwargs["tier"])
    return verdict.model_copy(update={"input_identity": before if before is not None and before == after else None})


def sibling_tickets_block(own: Ticket, others: list[Ticket], settled: set[str]) -> str:
    """Describe the most overlapping confirmed, independent tickets."""
    matches = []
    for sibling in others:
        if sibling.frontmatter.state != "confirmed" or sibling.stem == own.stem or sibling.stem in settled or sibling.stem in own.depends or own.stem in sibling.depends:
            continue
        shared = sorted({path for path in sibling.scope_fence if any(_path_overlap(path, own_path) for own_path in own.scope_fence)})
        if shared:
            matches.append((sibling, shared))
    matches.sort(key=lambda match: (-len(match[1]), match[0].stem))
    return (
        "\n\n".join(
            f"{ticket.stem}\nShared fence paths: {', '.join(shared)}\n{re.split(r'(?im)^\s*Scope out\s*:', ticket.sections['Scope in / Scope out'])[0][:1500]}" for ticket, shared in matches[:5]
        )
        or "none"
    )


def review_target(repo: Path, stem: str, text: str) -> Ticket:
    """Use the complete ticket admission predicate, including reserved stems."""
    ticket = validate_ticket(stem, text, repo)
    if findings := lint_findings(ticket, repo):
        raise TicketInvalid(findings)
    return ticket


def _base_render(repo: Path, ticket: Ticket, text: str, specs_dir: Path) -> str:
    spec = load_spec((specs_dir / "implement.md").read_text())
    inputs = implement_inputs(repo, text, ticket, ())
    return render(spec, {**inputs, "retry_findings": "none"})


async def prior_review(git, repo, events, stem, text) -> str:
    """Render the latest recorded findings and changes to the text they judged."""
    event = next((e for e in reversed(events) if e.type == EventType.SIGNAL and e.ticket == stem and e.body.get("signal") == "requisition_verdict" and "findings" in e.body), None)
    if event is None:
        return FIRST_REVIEW
    body = event.body
    judged = await git._run(repo, "show", body["ticket_sha"])
    return render_prior_review(body["verdict"], body["findings"], judged, text)


def render_prior_review(verdict, findings, judged, text) -> str:
    """Render a review and the changes made since it judged the text."""
    findings_text = "\n".join(f"- [{f['code']}] {' '.join(f['message'].splitlines())}" for f in findings) or "- none"
    diff = "".join(difflib.unified_diff(judged.splitlines(keepends=True), text.splitlines(keepends=True))) or "(unchanged)"
    return f"Verdict: {verdict}\nFindings:\n{findings_text}\n\nDiff from the judged text:\n{diff}"


async def review_ticket(
    driver: Driver,
    *,
    repo: Path,
    stem: str,
    text: str,
    specs_dir: Path,
    coverage_map: Path | None,
    tier: AgentTier,
    stem_slot: str,
    run_seq: int,
    attempt: int,
    call_seq: int,
    expected_budget: float | Literal["surface", "eval"],
    prior: str,
    key_scope: str | None = None,
) -> RequisitionVerdict:
    spec = load_spec((specs_dir / "requisition_review.md").read_text())
    ticket_bytes = text.encode()
    from clutch.stages import _major

    sha = git_module.blob_sha(ticket_bytes)
    try:
        ticket = review_target(repo, stem, text)
    except TicketInvalid as exc:
        return RequisitionVerdict(
            produced_by_spec_version=_major(spec),
            produced_at_sha=sha,
            stem=stem,
            ticket_sha=sha,
            render_chars=0,
            spec_version=spec.meta.version,
            verdict="snag",
            summary="ticket lint failed",
            findings=exc.findings,
            mechanical="ticket lint",
            provider=None,
            model=None,
            calls=0,
        )
    try:
        base = _base_render(repo, ticket, text, specs_dir)
        chars = len(base)
    except RenderOverBound as exc:
        base = None
        chars = int(re.search(r"rendered prompt is (\d+) characters", exc.finding.message).group(1))
    common = dict(produced_by_spec_version=_major(spec), produced_at_sha=sha, stem=stem, ticket_sha=sha, render_chars=chars, spec_version=spec.meta.version)

    calls = 0

    def snag(message: str, mechanical: str, code: str = "requisition_review", road: str = "repair the ticket or review response and retry") -> RequisitionVerdict:
        return RequisitionVerdict(
            **common,
            verdict="snag",
            summary=message,
            findings=[Finding(code=code, message=message, paved_road=road, kind="authoring_error")],
            mechanical=mechanical,
            provider=None,
            model=None,
            calls=calls,
        )

    if chars > REQ_RENDER_HEADROOM * RENDER_BOUND_CHARS:
        return snag(f"base Implement render has {chars} characters, over authoring headroom", "render over headroom", "render_feasibility", "shrink or split the ticket at authoring")
    assert base is not None

    try:
        prompt = render(spec, {"ticket": text, "context": implement_inputs(repo, text, ticket, ())["context"], "prior_review": prior})
    except RenderOverBound as exc:
        return snag(str(exc), "review render over bound", road="shrink or split the ticket at authoring")

    event_context = dict(stem=stem, attempt=attempt, surface="requisition_review", run_seq=run_seq)
    outcome = "gate_failed"
    owns_watch = False
    name = f"requisition_review/call-{call_seq:02d}"
    spool_stem = f"{stem_slot}/{run_seq}"
    driver.spool.write(spool_stem, attempt, f"{name}/prompt.md", prompt)
    req = LLMRequest(surface="requisition_review", rendered=prompt, tier=tier, effort=spec.meta.effort, subject=stem, worktree=None)
    with ExitStack() as stack:
        try:
            if driver._active is None:
                owns_watch = True
                driver.begin_watch(
                    owner=stem_slot,
                    ticket=None,
                    run_sequence=run_seq,
                    surface="requisition_review",
                    workspace=repo,
                    expected_budget=expected_budget,
                    stuck_budget=REQUISITION_STUCK_S,
                    scope_fence=(),
                    attempt=attempt,
                )
                event = stack.enter_context(driver.stage(**event_context))
            calls += 1
            try:
                recorded = await driver.race(
                    lambda: llm_call(
                        driver.effects, driver.watched_llm(), req, driver.redactor, ticket=stem, stem=stem_slot, run_seq=scoped_seq(key_scope, run_seq), attempt=attempt, call_seq=call_seq
                    ),
                    REQUISITION_STUCK_S,
                )
            except _StuckBudget:
                outcome = "timeout"
                return snag("requisition review timed out", "timeout", road="retry the authoring review")
            except ProviderDrought, ProviderCallError:
                raise
            except Exception as exc:
                outcome = "infra_error"
                message = f"requisition review provider failed: {type(exc).__name__}: {exc}"
                driver.spool.write(spool_stem, attempt, f"{name}/error.txt", message)
                return snag(message, "provider error", road="repair the provider and retry the authoring review")
            result = LLMResult(**recorded)
            driver.spool.write(spool_stem, attempt, f"{name}/output.txt", result.text)
            try:
                reply = RequisitionReply.model_validate_json(unwrap_fence(result.text))
            except ValidationError as exc:
                message = f"invalid requisition review reply: {exc.error_count()} schema error(s)"
                return RequisitionVerdict(
                    **common,
                    calls=calls,
                    verdict="snag",
                    summary=message,
                    findings=[Finding(code="requisition_review", message=message, paved_road="reply with a schema-valid requisition verdict", kind="authoring_error")],
                    mechanical="invalid reply",
                    provider=result.provider,
                    model=result.model,
                )
            outcome = "ok" if reply.verdict == "approve" else "gate_failed"
            return RequisitionVerdict(
                **common,
                calls=calls,
                verdict=reply.verdict,
                reason_code=reply.reason_code,
                summary=reply.summary,
                findings=reply.findings,
                mechanical=None,
                provider=result.provider,
                model=result.model,
            )
        except BaseException:
            outcome = "infra_error"
            raise
        finally:
            if calls and owns_watch:
                event.end(outcome, run_seq=run_seq, calls=calls)
