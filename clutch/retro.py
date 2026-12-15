"""Lock-held retro receipts and the shared ordered journal window."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clutch.artifacts import Finding, NonBlank
from clutch.box import BOX_DIR, Box, ConflictAction, RepoPath, RereportJournal, TestIssue, read_registry
from clutch.config import Retro as RetroSettings
from clutch.config import SpikeKind
from clutch.driver import LlmStage
from clutch.gates import GateReport
from clutch.git import GitError
from clutch.journal import Event, EventType, total_spend
from clutch.specs import RENDER_BOUND_CHARS, REQ_RENDER_HEADROOM, RenderOverBound, load_spec, render
from clutch.tickets import CHECKS_FILE, artifact_path, read_tolerant, ticket_path

CONFLICT_PATH_MIN = 2
CONFLICT_PATH_TOP = 10

RETRO_FAILED = "retro_failed"
# The retro_check phase outcome for drain and serve.
RetroCheckOutcome = Literal["due", "not_due", "failed"]
_REPORT = re.compile(r"retro/([0-9]+)\Z")


def window_scratch_path(state_dir: Path, sequence: int, call_seq: int) -> Path:
    return state_dir / "scratch" / "retro" / str(sequence) / f"call-{call_seq:02d}" / "window.jsonl"


class RetroConstructionError(ValueError):
    def __init__(self):
        super().__init__("retro has no shared Driver; construct the pipeline with its shared Driver exposed through Pipeline.stages.driver")


class RetroProposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    recurs: NonBlank | None = None
    fixed_failure: NonBlank
    overcorrection_risk: NonBlank
    proposed_spec_paths: list[Annotated[str, Field(pattern=r"^specs/[a-z0-9_-]+\.md$")]] = []
    test_issue: TestIssue | None = None
    conflict_action: ConflictAction | None = None
    proposed_paths: list[RepoPath] = []

    @model_validator(mode="after")
    def _coherent(self) -> "RetroProposal":
        if bool(self.proposed_spec_paths) == bool(self.proposed_paths) or ((self.test_issue is not None) + (self.conflict_action is not None)) != bool(self.proposed_paths):
            raise ValueError("choose spec paths or test paths with a test issue")
        return self


class RetroArtifact(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    proposals: list[RetroProposal]


def prior_findings(messages, events):
    from clutch.status import last_states

    states = last_states(events)
    return [
        {
            "id": m.id,
            "fixed_failure": m.fixed_failure,
            "status": m.status,
            "resolution_kind": m.resolution.kind if m.resolution else None,
            "resolution_link": m.resolution.link if m.resolution else None,
            "fix_merged": bool(m.resolution and m.resolution.kind == "ticket" and states.get(m.resolution.link) == "merged"),
        }
        for m in messages
        if m.message_class == "retro_finding"
    ]


async def validate_recurrences(artifact, findings):
    ids = {row["id"] for row in findings}
    errors = [
        Finding(code="retro_recurs", path="recurs", message=f"unknown prior finding: {p.recurs}", paved_road="choose an id from prior_findings or omit recurs")
        for p in artifact.proposals
        if p.recurs is not None and p.recurs not in ids
    ]
    return GateReport(code="retro_recurs", verdict="fail" if errors else "pass", findings=errors)


@dataclass(frozen=True)
class Window:
    boundary: str
    events: tuple[Event, ...]
    started_at: str | None
    sequence: int
    evidence: dict = field(default_factory=dict, init=False, compare=False)
    completed_checks: dict = field(default_factory=dict, init=False, compare=False)
    check_durations: dict = field(default_factory=dict, init=False, compare=False)


def project_window(events) -> Window:
    """Choose the boundary in journal order BEFORE any consumer filters its suffix."""
    snapshot = tuple(events)
    index, boundary, sequence = -1, "initial", 1
    for i, event in enumerate(snapshot):
        if event.type == EventType.EFFECT_COMPLETION and (match := _REPORT.fullmatch(event.key or "")):
            index, boundary, sequence = i, event.key, int(match[1]) + 1
    suffix = snapshot[index + 1 :]
    started = snapshot[index].ts if index >= 0 else snapshot[0].ts if snapshot else None
    return Window(boundary, suffix, started, sequence)


def suppressing_failure(window: Window) -> Event | None:
    """A matching failure holds only until a merge later in journal order."""
    failure = None
    for event in window.events:
        if event.type == EventType.SIGNAL and event.body.get("kind") == RETRO_FAILED and event.body.get("window_boundary") == window.boundary:
            failure = event
        elif event.type == EventType.STATE_TRANSITION and event.body.get("to") == "merged":
            failure = None
    return failure


def measurements(window: Window) -> dict:
    """Only durable production emitters contribute operands; identities fold per invocation."""
    from clutch.mergequeue import CONFLICT_FACTS
    from clutch.rework import REWORK_ORDER

    merges, calls = [], []
    conflict_paths = {}
    spikes = {kind: set() for kind in get_args(SpikeKind)}
    sequences, running, durations, completed_calls = {}, {}, {}, set()
    for event in window.events:
        body, stem = event.body, event.ticket
        identity = (stem, sequences.get(stem, 0))
        if event.type == EventType.STATE_TRANSITION:
            if body.get("routed") == "reject_queue":
                spikes["reject"].add(identity)
            if body.get("to") in ("premise_failed", "infra_error"):
                spikes[body["to"].replace("_", "-")].add(identity)
            if body.get("to") == "running":
                sequences[stem] = sequences.get(stem, 0) + 1
                running[stem] = event.ts
            elif body.get("to") == "merged":
                merges.append({"ticket": stem, "commit": body.get("commit"), "identity": identity})
                durations[identity] = (datetime.fromisoformat(event.ts) - datetime.fromisoformat(running[stem])).total_seconds() if stem in running else None
            elif body.get("to") == "gate_failed":
                spikes["gate-failure"].add(identity)
        elif event.type == EventType.SIGNAL:
            if body.get("signal") == "reject_arrival":
                spikes["reject"].add(identity)
            if body.get("kind") in ("flake_detected", "tombstone_auto_reopened"):
                spikes["flake" if body["kind"] == "flake_detected" else "escape"].add(event.key)
            if body.get("signal") == REWORK_ORDER:
                spikes["rework"].add((stem, body["attempt"]))
            if body.get("kind") == CONFLICT_FACTS:
                if body.get("integration_red_paths"):
                    spikes["integration-red"].add(identity)
                for path in set(body.get("conflicted_paths", [])):
                    rung = "mechanical" if path in body.get("strategy_paths", []) else body["resolving_rung"]
                    rungs = conflict_paths.setdefault(path, {})
                    rungs[rung] = rungs.get(rung, 0) + 1
        elif event.type == EventType.EFFECT_COMPLETION and (event.key or "").startswith("llm/"):
            if event.key not in completed_calls:
                calls.append(event)
                completed_calls.add(event.key)
    unique = list({(row["ticket"], row["commit"]): row for row in merges}.values())
    costs = [event.body["cost"] for event in calls if "cost" in event.body]

    def tokens(field):
        values = [cost.get(field) for cost in costs]
        return {"known": sum(value for value in values if value is not None), "unknown_calls": sum(value is None for value in values)}

    return {
        "conflict_paths": sorted(
            ({"path": path, "conflicts": sum(rungs.values()), "rungs": rungs} for path, rungs in conflict_paths.items() if sum(rungs.values()) >= CONFLICT_PATH_MIN),
            key=lambda row: (-row["conflicts"], row["path"]),
        )[:CONFLICT_PATH_TOP],
        "merges": unique,
        "merged_count": len(unique),
        "usd": total_spend(calls),
        "input_tokens": tokens("input_tokens"),
        "output_tokens": tokens("output_tokens"),
        "spikes": {kind: len(ids) for kind, ids in spikes.items()},
        "elapsed_seconds": [{"ticket": row["ticket"], "commit": row["commit"], "actual_seconds": durations[tuple(row["identity"])]} for row in unique],
    }


def settled_count(window: Window) -> int:
    from clutch.status import CLOSED

    return len({e.ticket for e in window.events if e.ticket is not None and e.type == EventType.STATE_TRANSITION and e.body.get("to") in CLOSED})


def select_trigger(window: Window, evidence: dict, settings: RetroSettings, *, forced: bool) -> str | None:

    if forced:
        return "forced" if evidence["merged_count"] else None
    if not settings.enabled:
        return None
    if settings.merges.enabled and evidence["merged_count"] >= settings.merges.every:
        return "merges"
    if settings.settled.enabled and settled_count(window) >= settings.settled.every:
        return "settled"
    return next((kind for kind, count in evidence["spikes"].items() if settings.spikes.enabled and kind != "override" and kind in settings.spikes.kinds and count >= settings.spikes.count), None)


def due_trigger(window: Window, settings: RetroSettings, *, forced: bool) -> str | None:
    return select_trigger(window, measurements(window), settings, forced=forced)


async def production_evidence(window, checkout):
    """Completed Check invoices belong to the ticket-plane commit recorded by their effect."""
    from clutch.stages import Invoice

    evidence = measurements(window)
    if checkout.config.retro.test_timing:
        evidence["tests"] = {}
    if checkout.config.retro.coverage:
        evidence["coverage"] = {}
    checks, counted, invoices, observations = {}, set(), {}, []
    for event in window.events:
        stem = event.ticket
        if event.type == EventType.EFFECT_COMPLETION and (event.key or "").startswith(f"ticket-plane/{stem}/") and (event.key or "").endswith("/checks"):
            checks[stem] = event
            if event.key not in invoices:
                commit = event.body["result"]["commit"]
                text = await checkout.git._run(checkout.repo, "show", f"{commit}:{artifact_path(stem, CHECKS_FILE)}")
                invoice = Invoice.model_validate_json(text)
                invoices[event.key] = invoice
                observations.extend((invoice.stem, report.code, report.verdict, report.code in invoice.bypassed) for report in invoice.reports)
                for report in invoice.reports:
                    if checkout.config.retro.test_timing and report.timing is not None:
                        timing = report.timing
                        summary = evidence["tests"].setdefault(report.code, {"runs": [], "slow": {}})
                        summary["runs"].append({"ticket": invoice.stem, "seconds": timing.seconds, "passed": timing.passed, "failed": timing.failed, "skipped": timing.skipped})
                        for nodeid, seconds in timing.slow.items():
                            row = summary["slow"].setdefault(nodeid, {"max_seconds": seconds, "runs": 0})
                            row["max_seconds"] = max(row["max_seconds"], seconds)
                            row["runs"] += 1
                    if checkout.config.retro.coverage and report.coverage is not None:
                        coverage = report.coverage
                        summary = evidence["coverage"].setdefault(report.code, {"percent": coverage.percent, "files": {}})
                        summary["percent"] = coverage.percent
                        for path, percent in coverage.files.items():
                            row = summary["files"].setdefault(path, {"latest": percent, "min": percent, "runs": 0})
                            row["latest"] = percent
                            row["min"] = min(row["min"], percent)
                            row["runs"] += 1
        if event.type != EventType.STATE_TRANSITION or event.body.get("to") != "merged":
            continue
        check = checks.pop(stem, None)
        if check is not None and check.key not in counted:
            counted.add(check.key)
            evidence["spikes"]["override"] += bool(invoices[check.key].bypassed)
    for row in evidence["elapsed_seconds"]:
        predicted = None
        if row["commit"] is not None:
            text = await checkout.git._run(checkout.repo, "show", f"{row['commit']}:{ticket_path(row['ticket'])}")
            minutes = read_tolerant(text).expected_minutes
            predicted = minutes * 60 if minutes is not None else None
        row["predicted_seconds"] = predicted
        row["divergence_seconds"] = row["actual_seconds"] - predicted if row["actual_seconds"] is not None and predicted is not None else None
    evidence["check_observations"] = observations
    window.completed_checks.clear()
    window.completed_checks.update({key: tuple((invoice.stem, report.code, report.verdict, report.code in invoice.bypassed) for report in invoice.reports) for key, invoice in invoices.items()})
    window.check_durations.clear()
    window.check_durations.update({key: tuple((report.code, report.duration_s) for report in invoice.reports) for key, invoice in invoices.items()})
    window.evidence.clear()
    window.evidence.update(evidence)
    return evidence


def render_report(window: Window, evidence: dict, provenance: dict, tombstones: list, artifact: RetroArtifact) -> str:
    record = {
        "window_boundary": window.boundary,
        "window_start": window.started_at,
        "window_final_event": asdict(window.events[-1]) if window.events else None,
        "provenance": provenance,
        "measurements": evidence,
        "calibration_divergence": evidence["elapsed_seconds"],
        "tombstone_digest": tombstones,
        "proposals": artifact.model_dump(exclude_defaults=True)["proposals"],
    }
    record["tombstone_reopens"] = [e.body for e in window.events if e.type == EventType.SIGNAL and e.body.get("kind") == "tombstone_auto_reopened"]
    from clutch.scorecard import panel_lines, project_scorecard

    card = project_scorecard(window)
    table = [
        "## Surface scorecard",
        "",
        "| Surface | Evaluated tickets | Catches | Escapes | Bypass count | Catch rate | Escape rate | Total hours | p50 seconds | Prune candidate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in card.surfaces:
        surface = row.surface.replace("|", "\\|").replace("\n", " ")
        p50 = f"{row.p50_seconds:.4f}" if row.p50_seconds is not None else "-"
        table.append(
            f"| {surface} | {row.evaluated_tickets} | {row.catches} | {row.escapes} | {row.bypass_count} | {row.catch_rate:.4f} | {row.escape_rate:.4f} | {row.total_hours:.4f} | {p50} | {str(row.prune_candidate).lower()} |"
        )
    table.extend(panel_lines(card))
    return "# Retro receipt\n\n```json\n" + json.dumps(record, indent=2, sort_keys=True) + "\n```\n\n" + "\n".join(table) + "\n"


class Retro:
    """Invoked only by the lock holder; constructing this hook performs no effects."""

    def __init__(self, checkout, pipeline):
        self.checkout, self.pipeline = checkout, pipeline
        self.due = False

    def driver(self):
        stages = getattr(self.pipeline, "stages", None)
        driver = getattr(stages, "driver", None)
        if driver is None:
            raise RetroConstructionError()
        return driver

    async def abort_current(self):
        driver = getattr(getattr(self.pipeline, "stages", None), "driver", None)
        if driver is not None:
            await driver.abort_current()

    async def commit_report(self, driver, window, text):
        path = f"tickets/retro/{window.sequence:06d}.md"
        unfinished = any(e.type == EventType.EFFECT_INTENT and e.key == f"retro/{window.sequence}" for e in self.checkout.journal.read())

        async def commit():
            # Git may have committed before the completion append crashed. Finish that
            # same effect; the file remains outside the window boundary until completion.
            recorded = await self.committed_report(window) if unfinished else None
            if recorded is not None:
                return recorded
            driver.spool._fs.write(self.checkout.repo / path, driver.redactor.scrub(text).encode())
            sha = await self.checkout.git.commit(self.checkout.repo, f"clutch: retro {window.sequence:06d}", only=[path])
            return {"commit": sha}

        result = await driver.effects.run(commit, key=f"retro/{window.sequence}", ticket=None)
        await self.emit_proposals(f"retro/{window.sequence}")
        return result

    async def emit_proposals(self, report_key, completed=None):
        """Only the completed effect's committed receipt can supply proposal evidence."""
        c = self.checkout
        if completed is None:
            completed = next((e for e in c.journal.read() if e.type == EventType.EFFECT_COMPLETION and e.key == report_key and _REPORT.fullmatch(e.key or "")), None)
        if completed is None:
            return
        sequence = int(_REPORT.fullmatch(report_key)[1])
        text = await c.git._run(c.repo, "show", f"{completed.body['result']['commit']}:tickets/retro/{sequence:06d}.md")
        # The predecessor's explicit recovery seam also accepts a plain operator receipt.
        if not text.startswith("# Retro receipt\n\n```json\n"):
            return
        artifact = RetroArtifact.model_validate({"proposals": json.loads(text.split("```json\n", 1)[1].split("\n```", 1)[0])["proposals"]})
        from clutch.daemon import storm_producer_for_config
        from clutch.status import last_states
        from clutch.storm import arrival_id

        box = storm_producer_for_config(c.config, fs=c.fs, journal=c.journal, clock=c.clock)
        messages = box.messages()
        origins = {message.origin for message in messages}
        for proposal in artifact.proposals:
            fields = proposal.model_dump(exclude_defaults=True)
            canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            proposal_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
            if proposal.recurs is not None:
                message = next(m for m in messages if m.id == proposal.recurs and m.message_class == "retro_finding")
                occurrence = arrival_id("retro-recurrence", report_key, proposal_id)
                history = c.journal.read()
                if any(e.type == EventType.EFFECT_COMPLETION and e.key in (f"retro-recurrence/{message.id}/{occurrence}", f"box-rereport/{message.id}/{occurrence}") for e in history):
                    continue
                rereport_key = f"box-rereport/{message.id}/{occurrence}"
                if (message.resolution and message.resolution.kind == "tombstone") or any(e.type == EventType.EFFECT_INTENT and e.key == rereport_key for e in history):
                    box.record_rereport(message.id, occurrence_id=occurrence)
                else:
                    merged = bool(message.resolution and message.resolution.kind == "ticket" and last_states(history).get(message.resolution.link) == "merged")
                    box.record_recurrence(message, occurrence, reopen=merged)
                messages = box.messages()
                continue
            origin = f"retro-proposal/{report_key}/{proposal_id}"
            if origin in origins:
                continue
            box.enqueue(
                message_class="retro_finding", origin=origin, summary=proposal.fixed_failure, retro_report_key=report_key, **fields, occurrence_id=arrival_id("retro-proposal", report_key, proposal_id)
            )
            origins.add(origin)

    def tombstones(self):
        c = self.checkout
        box = Box(c.config.state_dir / BOX_DIR, c.fs, rereport=RereportJournal(c.journal))
        confirmed = {m.id: m for m in box.confirmed_tombstones(c.config.box_policy)}
        # Reopened records remain committed even after their queue resolution clears.
        from clutch.policy import policy_row

        confirmed.update({m.id: m for m in box.messages() if m.reopen and c.config.box_policy[policy_row(m.message_class, m.bug_origin, m.has_repro)] == "confirmed"})
        digest = []
        for record, body in read_registry(c.repo):
            if record.kind != "tombstone":
                continue
            item = {**record.model_dump(), "body": body}
            if message := confirmed.get(record.id.removeprefix("tombstone-")):
                item.update(box_id=message.id, message_class=message.message_class, reports=message.reports, reopen=message.reopen)
            digest.append(item)
        return digest

    async def committed_report(self, window):
        c = self.checkout
        path = f"tickets/retro/{window.sequence:06d}.md"
        try:
            await c.git._run(c.repo, "show", f"HEAD:{path}")
        except GitError:
            return None
        commit = (await c.git._run(c.repo, "log", "-1", "--format=%H", "--", path)).strip()
        return {"commit": commit}

    def failure_report(self, identity):
        from clutch.daemon import storm_producer_for_config

        c = self.checkout
        storm_producer_for_config(c.config, fs=c.fs, journal=c.journal, clock=c.clock).enqueue(
            message_class="failure_report",
            origin=identity,
            stage="retro",
            outcome="infra_error",
            summary="Retro failed; inspect the redacted retro spools and engine log, repair the cause and complete a report through the lock-held retro hook to release this window",
            reason=identity,
            occurrence_id=identity,
        )

    async def __call__(self, *, forced=False):
        self.due = False
        c = self.checkout
        for event in c.journal.read():
            if event.type == EventType.EFFECT_COMPLETION and _REPORT.fullmatch(event.key or ""):
                await self.emit_proposals(event.key, event)
        window = project_window(c.journal.read())
        # No selection means no failure capture or writer construction.
        trigger = due_trigger(window, c.config.retro, forced=forced)
        if trigger is None:
            return None
        failure = suppressing_failure(window)
        if failure is not None:
            self.failure_report(failure.key)
            return None
        self.due = True
        evidence = await production_evidence(window, c)
        driver = self.driver()
        error_code = None
        try:
            if any(e.type == EventType.EFFECT_INTENT and e.key == f"retro/{window.sequence}" for e in window.events) and await self.committed_report(window) is not None:
                return await self.commit_report(driver, window, "")
            from clutch.runner import SPECS_DIR, call_timeout

            spec = load_spec((SPECS_DIR / "retro.md").read_text())
            head = await c.git.rev_parse(c.repo, "HEAD")
            provenance = {"head": head, "spec_version": spec.meta.version, "at": c.clock().isoformat()}
            from clutch.daemon import storm_producer_for_config

            box = storm_producer_for_config(c.config, fs=c.fs, journal=c.journal, clock=c.clock)
            prior = prior_findings(box.messages(), c.journal.read())
            consumed = {"events": [asdict(e) for e in window.events], "measurements": evidence, "provenance": provenance}
            call_seq = 0

            def render_input(material, findings):
                nonlocal call_seq
                call_seq += 1
                retries = json.dumps([f.model_dump() for f in findings])
                try:
                    prompt = render(spec, {"window": json.dumps(material, sort_keys=True), "prior_findings": json.dumps(prior, sort_keys=True), "retry_findings": retries})
                    if len(prompt) <= RENDER_BOUND_CHARS * REQ_RENDER_HEADROOM:
                        return prompt
                except RenderOverBound:
                    pass
                path = window_scratch_path(c.config.state_dir, window.sequence, call_seq)
                text = "".join(json.dumps(event, sort_keys=True) + "\n" for event in material["events"])
                driver.spool._fs.write(path, driver.redactor.scrub(text).encode())
                on_demand = {"events_path": str(path.resolve()), "measurements": material["measurements"], "provenance": material["provenance"]}
                return render(spec, {"window": json.dumps(on_demand, sort_keys=True), "prior_findings": json.dumps(prior, sort_keys=True), "retry_findings": retries})

            async def review_recurrences(artifact, call_seq):
                return await validate_recurrences(artifact, prior)

            stage = LlmStage(surface="retro", emits=RetroArtifact, gates=[], render=render_input, review=review_recurrences)
            result = await driver.run(
                stage,
                consumed,
                ticket=None,
                subject=f"window-{window.sequence}",
                run_seq=window.sequence,
                attempt=1,
                workspace=c.repo,
                tier=spec.meta.tier,
                effort=spec.meta.effort,
                stuck_budget=call_timeout(c.config),
                expected_budget="surface",
                scope_fence=(),
            )
            if result.outcome != "ok":
                error_code = result.outcome
                raise ValueError(result.outcome)
            tombstones = self.tombstones()
            text = render_report(window, evidence, provenance, tombstones, result.artifact)
            return await self.commit_report(driver, window, text)
        except Exception as exc:
            identity = f"retro-failed/{window.boundary}/{trigger}"
            body = {"kind": RETRO_FAILED, "window_boundary": window.boundary, "trigger": trigger, "error_code": error_code or type(exc).__name__}
            c.journal.append(EventType.SIGNAL, body, ticket=None, key=identity)
            driver.log.event(RETRO_FAILED, error=str(exc), window_boundary=window.boundary, trigger=trigger)
            self.failure_report(identity)
            return None
