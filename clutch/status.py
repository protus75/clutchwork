"""The `status` projection: a deterministic, write-free fold of the journal.

A projection, never an authority: no gate or dispatch decision reads its rendering.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import Literal

from clutch.control import UNKNOWN_STEM_REASON
from clutch.journal import Event, EventType, total_spend
from clutch.retro import Window, project_window
from clutch.scorecard import Scorecard, panel_lines, project_scorecard
from clutch.tickets import INTAKE_SIGNAL

# A no-op proof settles a stem just as a merge does.
SETTLED = frozenset({"merged", "already_satisfied"})
RETIRED = frozenset({"rejected"})
CLOSED = SETTLED | RETIRED


@dataclass(frozen=True)
class Status:
    merged: tuple[str, ...]
    in_flight: tuple[str, ...]
    blocked: tuple[tuple[str, str], ...]  # (stem, the non-merged terminal its last run ended in)
    intake: tuple[tuple[str, str, str, str], ...]  # (stem, source, state, commit) per intake commit
    spend_usd: float
    interrupted: tuple[str, ...] = ()
    box: tuple[tuple[str, str, str, str], ...] = ()
    reject: tuple[tuple[str, Mapping], ...] = ()
    verdict_refusals: tuple[tuple[str, str], ...] = ()
    verdict_decisions: tuple[tuple[str, str, str, str, str], ...] = ()
    tombstones: tuple[tuple[str, str, int], ...] = ()
    reopens: tuple[Mapping, ...] = ()
    scorecard: Scorecard = field(default_factory=lambda: project_scorecard(project_window(())))
    provenance: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    overdue: tuple[str, ...] = ()


def overdue(events, config):
    """Manual maintenance reminders derived only from journal history."""
    from clutch import calibration
    from clutch.retro import due_trigger, measurements, settled_count

    events = tuple(events)
    if not events:
        return {}
    lines = {}
    window = project_window(events)
    trigger = due_trigger(window, config.retro, forced=False) if config.retro.enabled else None
    if trigger is not None:
        evidence = measurements(window)
        detail = (
            f"{evidence['merged_count']} tickets merged"
            if trigger == "merges"
            else f"{settled_count(window)} tickets settled"
            if trigger == "settled"
            else f"{evidence['spikes'][trigger]} {trigger} events"
        )
        lines["retro"] = f"retro overdue: {detail} since the last retro; run `clutch engine retro`"
    if calibration.due(events, config.calibration.every):
        lines["calibration"] = f"calibration overdue: {calibration.pending(events)} Implement calls completed since the last calibration; run `clutch engine calibrate`"
    return lines


def reject_queue(events: Iterable[Event]) -> dict[str, Mapping]:
    """Latest routed terminal or legacy arrival still awaiting an operator verdict."""
    terminals: dict[str, Mapping] = {}
    waiting: dict[str, Mapping] = {}
    for e in events:
        if e.ticket is None:
            continue
        if e.type == EventType.STATE_TRANSITION and e.body.get("to") != "running":
            terminals[e.ticket] = e.body
            waiting.pop(e.ticket, None)
            if e.body.get("routed") == "reject_queue":
                waiting[e.ticket] = e.body
        elif e.type == EventType.SIGNAL and e.body.get("signal") == "reject_arrival":
            if e.ticket in terminals:
                waiting[e.ticket] = terminals[e.ticket]
        elif e.type == EventType.SIGNAL and e.body.get("signal") == "reject_verdict":
            waiting.pop(e.ticket, None)
    return {stem: body for stem, body in waiting.items() if terminals[stem].get("to") not in SETTLED}


def latest_transitions(events: Iterable[Event]) -> dict[str, Event]:
    """Each stem's latest transition with a target."""
    return {e.ticket: e for e in events if e.type == EventType.STATE_TRANSITION and e.ticket is not None and "to" in e.body}


def last_states(events: Iterable[Event]) -> dict[str, str]:
    """Each stem's latest run-state transition target."""
    return {stem: e.body["to"] for stem, e in latest_transitions(events).items()}


@dataclass(frozen=True)
class AdmissionFacts:
    states: Mapping[str, str]
    settled: frozenset[str]
    orphans: frozenset[str]
    reject: frozenset[str]


def admission_facts(events: Iterable[Event]) -> AdmissionFacts:
    from clutch.reconcile import orphans
    from clutch.rework import settled_dependencies

    history = tuple(events)
    return AdmissionFacts(last_states(history), settled_dependencies(history), frozenset(orphans(history)), frozenset(reject_queue(history)))


@dataclass(frozen=True)
class Admission:
    outcome: Literal["admit", "noop", "refuse"]
    message: str = ""
    paved_road: str = ""


def run_admission(stem, facts, file_exists, ticket, intake_decision=None, stray=()):
    """Dispatch admission; ticket is the full disk validation, including evidence."""
    from clutch.tickets import ticket_path

    if stray:
        return intake_stray_admission(stray)
    road = f"fix the ticket, then `engine run {stem}` again"
    for label, decision in (("failed intake", intake_decision), ("is invalid", ticket)):
        if isinstance(decision, list) and decision:
            return Admission("refuse", f"{ticket_path(stem)} {label}: " + "; ".join(f"[{f.code}] {f.message} ({f.paved_road})" for f in decision), road)
    if not file_exists:
        return Admission("refuse", f"{ticket_path(stem)} does not exist", f"author it with `clutch ticket new {stem}`, fill it, then `clutch engine run {stem}`")
    if facts.states.get(stem) == "merged" or ticket.frontmatter.state == "merged":
        return Admission("refuse", f"{stem} is already merged", "author follow-up work as a new stem with `ticket new`")
    if ticket.frontmatter.state != "confirmed":
        return Admission("refuse", f"{stem} is `state: {ticket.frontmatter.state}`, not confirmed", f"set `state: confirmed` in {ticket_path(stem)} to dispatch it, or author a new stem")
    if unmerged := [d for d in ticket.depends if d not in facts.settled]:
        return Admission("refuse", f"{stem} depends on unmerged {', '.join(unmerged)}", " then ".join(f"`engine run {d}`" for d in unmerged) + f" first, then `engine run {stem}`")
    return Admission("admit")


def intake_stray_admission(stray):
    return Admission(
        "refuse",
        f"staged changes outside pending ticket files: {', '.join(stray)}",
        "unstage them; a ticket-plane commit carries only `tickets/<stem>/ticket.md` and regular, non-symlink evidence files for that pending stem",
    )


def review_admission(stem, facts, file_exists, ticket, intake_decision=None, stray=(), pending=False):
    """Review admission; ticket is validated main text, or claimed pending text."""
    from clutch.tickets import stem_findings, ticket_path

    if findings := stem_findings(stem):
        return Admission("refuse", findings[0].message, findings[0].paved_road)
    if pending and stray:
        return intake_stray_admission(stray)
    road = f"fix the ticket and retry `ticket review {stem}`"
    if pending and isinstance(intake_decision, list) and intake_decision:
        return Admission("refuse", f"{ticket_path(stem)} failed intake: " + "; ".join(f.message for f in intake_decision), road)
    if not file_exists:
        return Admission("refuse", f"{ticket_path(stem)} does not exist", f"author the ticket before `ticket review {stem}`")
    if facts.states.get(stem) in CLOSED:
        return Admission("refuse", f"{stem} is settled or rejected", "author follow-up work as a new ticket")
    if isinstance(ticket, list) and ticket:
        return Admission("refuse", f"{ticket_path(stem)} is invalid: " + "; ".join(f.message for f in ticket), road)
    return Admission("admit")


def order_admission(stem, facts, file_exists, lock_holder, ticket=None):
    from clutch.tickets import ticket_path

    if not file_exists:
        return Admission("refuse", f"{ticket_path(stem)} does not exist", f"author it with clutch ticket new {stem}")
    state = facts.states.get(stem)
    if state == "running" and (stem not in facts.orphans or lock_holder is not None):
        return Admission("refuse", f"{stem} is running; editing a ticket during its run stops it with ticket_changed", "reorder it after the run ends")
    if state in CLOSED:
        return Admission("refuse", f"{stem} is {state}", "author follow-up work as a new ticket")
    if isinstance(ticket, list) and ticket:
        return Admission("refuse", ticket[0].message, ticket[0].paved_road)
    return Admission("admit")


def lint_admission(stem, facts, file_exists):
    if not file_exists:
        return Admission("refuse", "no ticket file", "create tickets/<stem>/ticket.md with clutch ticket new <stem>")
    if facts.states.get(stem) in CLOSED:
        return Admission("noop")
    return Admission("admit")


def _box_admission(id, messages):
    message = next((m for m in messages if m.id == id), None)
    if message is None:
        return Admission("refuse", f"unknown box id {id}", "name ids that `clutch view status` lists")
    if message.resolution is not None:
        return Admission("noop", f"{id}: already resolved -> {message.resolution.link}")
    return Admission("admit")


def triage_admission(id, messages):
    return _box_admission(id, messages)


def dismiss_admission(id, messages):
    return _box_admission(id, messages)


def verdict_refusal(facts: AdmissionFacts, stem: str, kill: bool, draft: bool, interrupted: set[str]) -> tuple[str, str] | None:
    """Apply verdict admission after the interrupted runs have been reaped."""
    last = "abandoned" if stem in interrupted else facts.states.get(stem)
    if last == "running":
        return f"{stem} is running", "wait for its terminal, then retry"
    if kill:
        if last in SETTLED:
            return f"{stem} is settled", "leave settled work in place"
    elif not draft and (stem in interrupted or stem not in facts.reject):
        return f"{stem} is neither a draft nor in the Reject queue", "run `status` to list the Reject queue"
    return None


def confirm_admission(facts, stem, draft, interrupted):
    refusal = verdict_refusal(facts, stem, False, draft, interrupted)
    return Admission("refuse", *refusal) if refusal else Admission("admit")


def reject_admission(facts, stem, draft, interrupted):
    refusal = verdict_refusal(facts, stem, True, draft, interrupted)
    return Admission("refuse", *refusal) if refusal else Admission("admit")


def project(events: Iterable[Event], *, alive: bool = True, box=None, policy=None, window: Window | None = None, provenance: Mapping[str, str] | None = None, overdue=()) -> Status:
    events = list(events)
    from clutch.reconcile import orphans

    last = last_states(events)
    done = CLOSED
    interrupted = set(orphans(events)) if not alive else set()
    intake = tuple(
        (e.ticket, e.body["source"], e.body["state"], e.body["commit"])
        for e in events
        if e.type == EventType.SIGNAL and e.body.get("signal") == INTAKE_SIGNAL and e.ticket is not None and last.get(e.ticket) not in done
    )
    spend = total_spend(events)
    messages = box.messages() if box is not None else []
    unresolved_ids = {m.id for m in messages if m.resolution is None}
    resolved_stems = set()
    resolved_verbs = set()
    decisions = []
    for e in reversed(events):
        if e.type != EventType.SIGNAL:
            continue
        if e.ticket is not None and e.body.get("signal") in {"draft_confirmed", "reject_verdict"}:
            resolved_stems.add(e.ticket)
        if e.body.get("kind") == "control_decision" and not e.body.get("stem"):
            if e.body.get("decision") == "accepted" and e.body.get("verb"):
                resolved_verbs.add(e.body["verb"])
            elif e.body.get("verb") in resolved_verbs:
                continue
        if e.body.get("kind") == "control_decision" and e.body.get("decision") in {"stale", "rejected"} and e.body.get("stem") not in resolved_stems:
            if e.body.get("decision") == "stale" and e.body.get("stem") and e.body.get("reason") == UNKNOWN_STEM_REASON:
                continue
            decisions.append((e.body["request_id"], e.body["verb"] or "", e.body.get("stem") or "", e.body["decision"], e.body["reason"]))

    def row(m):
        label = (
            ("reopened" if m.reopen else "pending")
            if m.status == "pending"
            else (f"author -> {m.resolution.link}" if m.resolution.kind == "ticket" else f"tombstone -> {m.resolution.link}" if m.resolution.kind == "tombstone" else "declined")
        )
        summary = m.summary.splitlines()[0]
        return (m.id, m.message_class, label, summary if len(summary) <= 120 else summary[:117] + "...")

    return Status(
        box=tuple(row(m) for m in messages),
        merged=tuple(sorted(s for s, to in last.items() if to == "merged")),
        in_flight=tuple(sorted(s for s, to in last.items() if to == "running" and s not in interrupted)),
        interrupted=tuple(sorted(s for s, to in last.items() if to == "running" and s in interrupted)),
        blocked=tuple(sorted((s, to) for s, to in last.items() if to != "running" and to not in done)),
        intake=intake,
        spend_usd=spend,
        reject=tuple(sorted(reject_queue(events).items())),
        verdict_refusals=tuple(
            (e.ticket, e.body["result"]["refusal"])
            for e in events
            if e.type == EventType.EFFECT_COMPLETION
            and (e.key or "").startswith("ticket-plane/")
            and isinstance(e.body.get("result"), dict)
            and e.body["result"].get("refusal")
            and e.ticket is not None
            and last.get(e.ticket) not in done
        ),
        verdict_decisions=tuple(reversed(decisions)),
        tombstones=tuple((m.id, m.message_class, m.reports) for m in box.confirmed_tombstones(policy)) if box is not None else (),
        reopens=tuple(e.body for e in events if e.type == EventType.SIGNAL and e.body.get("kind") == "tombstone_auto_reopened" and e.body.get("box_id") in unresolved_ids),
        scorecard=project_scorecard(window if window is not None else project_window(events)),
        provenance=MappingProxyType(dict(provenance or {})),
        overdue=tuple(overdue),
    )


def _bounded_box(box, limit):
    resolved = [row for row in box if row[2] not in {"pending", "reopened"}]
    selected = resolved if limit is None else resolved[-limit:] if limit else []
    selected_ids = {row[0] for row in selected}
    return tuple(row for row in box if row[2] in {"pending", "reopened"} or row[0] in selected_ids), len(selected), len(resolved)


def bound_status_payload(status: Status, *, short: bool = False, merged_limit: int | None = 20, resolved_box_limit: int | None = 20) -> dict:
    if short:
        merged_limit = resolved_box_limit = 0
    box, shown, total = _bounded_box(status.box, resolved_box_limit)
    merged = status.merged if merged_limit is None else status.merged[-merged_limit:] if merged_limit else ()
    result = {item.name: getattr(status, item.name) for item in fields(status)}
    result.update(
        merged=list(merged),
        box=[list(row) for row in box],
        history={
            "merged": {"shown": len(merged), "total": len(status.merged), "limit": merged_limit},
            "resolvedBox": {"shown": shown, "total": total, "limit": resolved_box_limit},
        },
    )
    if short:
        result.pop("scorecard", None)
        result.pop("tombstones", None)
    return result


def render(status: Status, *, short: bool = False, resolved_box_limit: int | None = 20) -> str:
    def block(name: str, lines: Iterable[str]) -> str:
        return f"{name}:\n" + ("\n".join(f"- {line}" for line in lines) or "(none)")

    pending_box = tuple(row for row in status.box if row[2] in {"pending", "reopened"})
    resolved_count = len(status.box) - len(pending_box)
    box_rows, resolved_shown, _ = _bounded_box(status.box, 0 if short else resolved_box_limit)
    box_header = f"Suggestion Box ({len(pending_box)} pending, {resolved_count} resolved"
    if not short and resolved_shown < resolved_count:
        box_header += f"; showing {resolved_shown} resolved"
    box_header += ")"
    sections = [
        f"merged:\n{len(status.merged)}",
        block("in flight", status.in_flight),
        *((block("interrupted (the engine stopped mid-run; reject it, or start the engine to rerun it)", status.interrupted),) if status.interrupted else ()),
        block("blocked", (f"{stem}: {to}" for stem, to in status.blocked)),
        block("intake", (f"{stem}: source: {source}, state: {state}, commit {commit[:12]}" for stem, source, state, commit in status.intake)),
        f"spend:\n${status.spend_usd:.2f}",
        block("Reject queue", (f"{stem}: {body['to']} at {body.get('stage', 'unknown')} -- ticket confirm {stem} after editing, or ticket reject {stem}" for stem, body in status.reject)),
        block(
            box_header,
            (f"{id}: {cls}: {label}: {summary}" for id, cls, label, summary in box_rows),
        ),
    ]
    if not short:
        sections.append(block("Confirmed-class tombstones", (f"{id}: {cls}, {reports} re-reports" for id, cls, reports in status.tombstones)))
    sections.extend(
        (
            block("Tombstone reopens", (f"{body['box_id']}: reopened at {body['reports']} re-reports" for body in status.reopens)),
            *((block("Verdict refusals", (f"{stem}: {reason}" for stem, reason in status.verdict_refusals)),) if status.verdict_refusals else ()),
            *(
                (block("Verdict decisions", (f"{request}: {verb} {stem}: {decision} -- {reason}" for request, verb, stem, decision, reason in status.verdict_decisions)),)
                if status.verdict_decisions
                else ()
            ),
            *((block("overdue", status.overdue),) if status.overdue else ()),
        )
    )
    if short:
        sections.append(block("window provenance", (f"{key}: {value}" for key, value in sorted(status.provenance.items()))))
        return "\n\n".join(sections) + "\n"

    card = status.scorecard
    totals = [f"boundary: {card.boundary}", f"merged tickets: {card.merged_ticket_count}", f"spend: ${card.spend_usd:.2f}"]
    for direction, tokens in card.tokens.items():
        totals.append(f"{direction} tokens: {tokens['known']} known, {tokens['unknown_calls']} unknown calls")
    totals.extend(f"{kind}: {count}" for kind, count in sorted(card.signal_counts.items()))
    totals.append(f"gate failures: {card.gate_failure_count}")
    table = [
        "## Surface scorecard",
        "| Surface | Evaluated tickets | Catches | Escapes | Bypass count | Catch rate | Escape rate | Prune candidate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in card.surfaces:
        surface = row.surface.replace("|", "\\|").replace("\n", " ")
        table.append(
            f"| {surface} | {row.evaluated_tickets} | {row.catches} | {row.escapes} | {row.bypass_count} | {row.catch_rate:.4f} | {row.escape_rate:.4f} | {str(row.prune_candidate).lower()} |"
        )
    table.extend(panel_lines(card))
    sections.extend(
        (
            block("current-window scorecard", totals),
            block("window provenance", (f"{key}: {value}" for key, value in sorted(status.provenance.items()))),
            "\n".join(table),
        )
    )
    return "\n\n".join(sections) + "\n"
