"""Durable Suggestion Box and decision registry formats."""

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, get_args

import yaml
from pydantic import AfterValidator, Field, ValidationError, model_validator

from clutch.artifacts import NonBlank, StrictModel, is_repo_relative
from clutch.inbox import CAPS, EvidencePaths, ReportDescriptor, SelfReport, bounded
from clutch.journal import EventType, Journal
from clutch.seams import FileSystem
from clutch.tickets import Frontmatter

BOX_DIR = "box"
MessageClass = Literal["suggestion", "failure_report", "override_report", "retro_finding", "bug_report", "roadmap_row"]
ConflictAction = Literal["strategy", "split"]
TestIssue = Literal["unit-io", "slow", "drift", "flaky", "coverage-hard", "over-mocking", "weak-assertion", "shared-state", "duplicate", "skip-rot"]


def _repo_path(value: str) -> str:
    if not is_repo_relative(value):
        raise ValueError("path must be nonblank and repository-relative without .. segments")
    return value


RepoPath = Annotated[str, AfterValidator(_repo_path)]
DeclineReasonCode = Literal["already-covered", "not-worth-churn", "too-speculative", "stale", "out-of-scope"]
DECLINE_REASON_CODES: tuple[DeclineReasonCode, ...] = get_args(DeclineReasonCode)
MESSAGE_CLASSES = get_args(MessageClass)
DECISIONS_DIR = "tickets/decisions"


class BoxError(Exception):
    """A box message or registry record is missing or invalid."""


class UnknownBoxId(BoxError):
    """A requested box message does not exist."""


class RereportCallbackRequired(BoxError):
    """The reopen signal must be durable before the queue is reopened."""


def normalize(reason: str) -> str:
    kept = " ".join(token for token in reason.split() if "/" not in token)
    return " ".join(re.sub(r"\d+", "", kept).split())


def signature(*fields: str, reason: str) -> str:
    payload = json.dumps([*fields, normalize(reason)], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


RoadmapKind = Frontmatter.model_fields["kind"].annotation
RoadmapPriority = Frontmatter.model_fields["priority"].annotation


class RoadmapRow(StrictModel):
    number: Annotated[int, Field(ge=1)]
    release: NonBlank
    stem: NonBlank
    owner: NonBlank
    kind: RoadmapKind
    priority: RoadmapPriority
    depends: list[NonBlank] = Field(default_factory=list)
    runs_before: list[NonBlank] = Field(default_factory=list)
    content: NonBlank
    plan: RepoPath


class Verdict(StrictModel):
    verdict: Literal["author", "tombstone", "declined"]
    produced_by_spec_version: NonBlank
    rationale: NonBlank
    reason_code: DeclineReasonCode | None = None

    @model_validator(mode="after")
    def _check_reason(self) -> "Verdict":
        if self.verdict == "author" and self.reason_code is not None:
            raise ValueError("author requires a null reason_code")
        return self


class Resolution(StrictModel):
    kind: Literal["ticket", "tombstone", "declined"]
    link: NonBlank


class Message(StrictModel):
    id: NonBlank
    seq: Annotated[int, Field(ge=1)]
    signature: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    message_class: MessageClass
    summary: NonBlank
    origin: NonBlank
    stage: str | None
    outcome: str | None
    bug_origin: Literal["self_diagnosed", "player"] | None
    has_repro: bool | None
    status: Literal["pending", "resolved"]
    verdict: Verdict | None
    resolution: Resolution | None
    retro_report_key: NonBlank | None = None
    fixed_failure: NonBlank | None = None
    overcorrection_risk: NonBlank | None = None
    proposed_spec_paths: list[Annotated[str, Field(pattern=r"^specs/[a-z0-9_-]+\.md$")]] = []
    test_issue: TestIssue | None = None
    conflict_action: ConflictAction | None = None
    proposed_paths: list[RepoPath] = []
    recurrences: Annotated[int, Field(ge=0)] = 0
    duplicate_count: Annotated[int, Field(ge=0)] = 0
    duplicate_sources: list[NonBlank] = Field(default_factory=list)
    reports: Annotated[int, Field(ge=0)] = 0
    reopen: bool = False
    report: ReportDescriptor | None = None
    report_arrivals: list[NonBlank] = []
    roadmap_row: RoadmapRow | None = None

    @model_validator(mode="after")
    def _coherent(self) -> "Message":
        if (self.roadmap_row is not None) != (self.message_class == "roadmap_row"):
            raise ValueError("roadmap_row is required exactly for roadmap_row messages")
        if self.report is not None and (self.message_class != "bug_report" or self.bug_origin != self.report.report.origin or self.has_repro != (self.report.custody.replay is not None)):
            raise ValueError("host report descriptor must agree with bug origin and copied replay")
        if self.report_arrivals and self.report is None:
            raise ValueError("report arrival receipts require host report custody")
        if (self.stage is None) != (self.outcome is None):
            raise ValueError("stage and outcome must both be set or both be null")
        if (self.bug_origin is not None and self.has_repro is not None) != (self.message_class == "bug_report"):
            raise ValueError("bug_origin and has_repro are required exactly for bug_report")
        if (self.status == "resolved") != (self.resolution is not None):
            raise ValueError("resolution is required exactly when resolved")
        evidence = (self.retro_report_key, self.fixed_failure, self.overcorrection_risk)
        if self.message_class == "retro_finding":
            if (
                any(value is None for value in evidence)
                or bool(self.proposed_spec_paths) == bool(self.proposed_paths)
                or ((self.test_issue is not None) + (self.conflict_action is not None)) != bool(self.proposed_paths)
            ):
                raise ValueError("retro_finding requires completed report and proposal evidence")
            if re.fullmatch(r"retro/[0-9]+", self.retro_report_key) is None:
                raise ValueError("retro_report_key must name a completed retro/<seq> effect")
        elif any(value is not None for value in evidence) or self.proposed_spec_paths or self.test_issue is not None or self.conflict_action is not None or self.proposed_paths:
            raise ValueError("proposal evidence is allowed only for retro_finding")
        return self


class RereportJournal:
    """Write-ahead receipts make each collapsing arrival count once across crashes."""

    def __init__(self, journal: Journal) -> None:
        self.journal = journal

    def __call__(self, message: Message) -> None:
        body = {"kind": "tombstone_auto_reopened", "box_id": message.id, "signature": message.signature, "reports": message.reports}
        key = f"tombstone-reopen/{message.id}/{message.reports}"
        prior = [e for e in self.journal.read() if e.key == key]
        if prior:
            if any(e.type != EventType.SIGNAL or e.body != body or e.ticket is not None for e in prior):
                raise BoxError("conflicting reopen evidence; restore the journal-backed reopen signal")
            return
        self.journal.append(EventType.SIGNAL, body, key=key)

    def record(self, message: Message, occurrence_id: str, apply: Callable[[int], None]) -> None:
        history = self.journal.read()
        key = f"box-rereport/{message.id}/{occurrence_id}"
        events = [e for e in history if e.key == key]
        if any(e.type == EventType.EFFECT_COMPLETION for e in events):
            return
        intent = next((e for e in events if e.type == EventType.EFFECT_INTENT), None)
        if intent is not None and (set(intent.body) != {"reports"} or type(intent.body["reports"]) is not int or intent.body["reports"] < 1):
            raise BoxError("invalid re-report receipt; restore its journal-backed occurrence evidence")
        if message.resolution is None or message.resolution.kind != "tombstone":
            if intent is not None and message.reopen and message.reports >= intent.body["reports"]:
                self.journal.append(EventType.EFFECT_COMPLETION, {"result": {"reports": intent.body["reports"]}}, key=key)
            return
        arrivals = [e for e in history if e.type == EventType.SIGNAL and e.body.get("kind") == "storm_occurrence" and e.body.get("signature") == message.signature]
        original = arrivals[0] if arrivals else None
        arrival = next((e for e in arrivals if e.body["occurrence_id"] == occurrence_id), None)
        tombstone = next((e for e in history if e.type == EventType.EFFECT_COMPLETION and e.key == f"ticket-plane/decisions/{message.resolution.link}"), None)
        if arrival is not None and (arrival == original or (tombstone is not None and history.index(arrival) < history.index(tombstone))):
            return
        if intent is None:
            reserved = [e.body["reports"] for e in history if e.type == EventType.EFFECT_INTENT and e.key is not None and e.key.startswith(f"box-rereport/{message.id}/")]
            reports = max([message.reports, *reserved]) + 1
            intent = self.journal.append(EventType.EFFECT_INTENT, {"reports": reports}, key=key)
        apply(intent.body["reports"])
        self.journal.append(EventType.EFFECT_COMPLETION, {"result": {"reports": intent.body["reports"]}}, key=key)


class Box:
    def __init__(self, root: Path, fs: FileSystem, *, arrival: Callable[..., object] | None = None, recover: Callable[[], None] | None = None, rereport: RereportJournal | None = None) -> None:
        self.root = root
        self.fs = fs
        self._arrival = arrival
        self._recover = recover
        self._rereport = rereport

    def messages(self) -> list[Message]:
        result = []
        for path in self.root.glob("*.json"):
            try:
                result.append(Message.model_validate_json(path.read_text()))
            except (OSError, ValidationError, ValueError) as exc:
                raise BoxError(f"invalid box file {path}: {exc}; move it out of the box directory or restore it from backup") from exc
        return sorted(result, key=lambda message: message.seq)

    def pending(self) -> list[Message]:
        return [message for message in self.messages() if message.status == "pending"]

    def get(self, id: str) -> Message:
        for message in self.messages():
            if message.id == id:
                return message
        raise UnknownBoxId(f"unknown box id {id}")

    def path(self, message: Message) -> Path:
        return self.root / f"{message.seq:06d}-{message.signature[:8]}.json"

    def _write(self, message: Message) -> None:
        self.fs.write(self.path(message), message.model_dump_json().encode())

    def enqueue(
        self,
        *,
        message_class: MessageClass,
        origin: str,
        summary: str,
        stage: str | None = None,
        outcome: str | None = None,
        reason: str | None = None,
        bug_origin: Literal["self_diagnosed", "player"] | None = None,
        has_repro: bool | None = None,
        occurrence_id: str | None = None,
        retro_report_key: str | None = None,
        fixed_failure: str | None = None,
        overcorrection_risk: str | None = None,
        proposed_spec_paths: Sequence[str] = (),
        test_issue: TestIssue | None = None,
        conflict_action: ConflictAction | None = None,
        proposed_paths: Sequence[str] = (),
        roadmap_row: RoadmapRow | None = None,
    ) -> tuple[str, bool]:
        if self._arrival is not None and (not isinstance(occurrence_id, str) or not occurrence_id.strip()):
            raise BoxError("occurrence_id must be a nonblank producer-supplied string; supply a fresh id for a distinct arrival and reuse it on retry")
        if (stage is None) != (outcome is None):
            raise BoxError("stage and outcome must both be set or both be null; pass both or neither")
        fields = (message_class, origin) if stage is None else (message_class, origin, stage, outcome)
        digest = signature(*fields, reason=summary if reason is None else reason)
        try:
            message = Message(
                id=f"box-000001-{digest[:8]}",
                seq=1,
                signature=digest,
                message_class=message_class,
                summary=summary,
                origin=origin,
                stage=stage,
                outcome=outcome,
                bug_origin=bug_origin,
                has_repro=has_repro,
                status="pending",
                verdict=None,
                resolution=None,
                retro_report_key=retro_report_key,
                fixed_failure=fixed_failure,
                overcorrection_risk=overcorrection_risk,
                proposed_spec_paths=list(proposed_spec_paths),
                test_issue=test_issue,
                conflict_action=conflict_action,
                proposed_paths=list(proposed_paths),
                roadmap_row=roadmap_row,
            )
        except ValidationError as exc:
            raise BoxError(f"invalid box message: {exc}; correct the fields named above and enqueue again") from exc
        return self._enqueue(message, occurrence_id)

    def _enqueue(self, message: Message, occurrence_id: str | None) -> tuple[str, bool]:
        digest = message.signature
        existing = self.messages()
        if self._arrival is not None:
            self._arrival(signature=digest, occurrence_id=occurrence_id, emitting_stage=message.stage, emitting_origin=message.origin)
            # An arrival may publish its trip report before this source message.
            existing = self.messages()
        seq = 0
        while True:
            for prior in existing:
                if prior.signature == digest:
                    if message.report is not None and occurrence_id in prior.report_arrivals:
                        return prior.id, False
                    self.record_rereport(prior.id, occurrence_id=occurrence_id)
                    if message.report is not None:
                        prior = self.get(prior.id)
                        self._write(prior.model_copy(update={"report_arrivals": [*prior.report_arrivals, occurrence_id]}))
                    return prior.id, False
            seq = max(seq + 1, max((prior.seq for prior in existing), default=0) + 1)
            try:
                self.fs.publish(self.root.with_name(self.root.name + ".seq") / f"{seq:06d}", b"")
                break
            except FileExistsError:
                existing = self.messages()
        id = f"box-{seq:06d}-{digest[:8]}"
        message = message.model_copy(update={"id": id, "seq": seq})
        self._write(message)
        return id, True

    def report_custody(self, arrival: str) -> ReportDescriptor | None:
        if re.fullmatch(r"[a-zA-Z0-9._:-]+", arrival) is None or arrival in {".", ".."}:
            raise BoxError("invalid arrival identity; supply a stable single filename token")
        path = self.root / "custody" / arrival / "report.json"
        return ReportDescriptor.model_validate_json(path.read_bytes()) if path.exists() else None

    def custody_report(self, arrival: str, report, evidence: dict[str, bytes]) -> ReportDescriptor:
        if existing := self.report_custody(arrival):
            return existing
        folder = Path("custody") / arrival
        paths = {}
        for kind, data in evidence.items():
            if kind not in CAPS or len(data) > CAPS[kind]:
                raise BoxError("invalid custody evidence; supply validated bounded replay/log bytes")
            path = folder / ("replay.json" if kind == "replay" else "log.txt")
            self.fs.write(self.root / path, data)
            paths[kind] = path.as_posix()
        descriptor = ReportDescriptor(report=report, custody=EvidencePaths(**paths))
        # The manifest is the publication boundary for a complete custody snapshot.
        self.fs.write(self.root / folder / "report.json", descriptor.model_dump_json().encode())
        return descriptor

    def enqueue_report(self, descriptor: ReportDescriptor, *, occurrence_id: str) -> tuple[str, bool]:
        if not occurrence_id.strip():
            raise BoxError("supply a stable nonblank report arrival identity")
        for kind in CAPS:
            if (value := getattr(descriptor.custody, kind)) is not None:
                bounded(self.root, value, kind)
        report = descriptor.report
        fields = [report.game_slug, report.anomaly_code, report.location, report.app_version] if isinstance(report, SelfReport) else ["bug_report", "player", occurrence_id]
        digest = hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()
        message = Message(
            id=f"box-000001-{digest[:8]}",
            seq=1,
            signature=digest,
            message_class="bug_report",
            summary=report.summary,
            origin="host-report",
            stage=None,
            outcome=None,
            bug_origin=report.origin,
            has_repro=descriptor.custody.replay is not None,
            status="pending",
            verdict=None,
            resolution=None,
            report=descriptor,
            report_arrivals=[occurrence_id],
        )
        return self._enqueue(message, occurrence_id)

    def recover(self) -> None:
        if self._recover is not None:
            self._recover()

    def record_duplicate(self, id: str, *, source: str) -> Message:
        if not isinstance(source, str) or not source.strip():
            raise BoxError("Supply a nonblank duplicate source")
        message = self.get(id)
        if message.status != "pending":
            raise BoxError(f"{id} is resolved, select a pending message")
        updated = message.model_copy(update={"duplicate_count": message.duplicate_count + 1, "duplicate_sources": [*message.duplicate_sources, source.strip()]})
        self._write(updated)
        return updated

    def record_rereport(self, id: str, *, occurrence_id: str | None = None) -> None:
        message = self.get(id)
        if self._rereport is None and (message.resolution is None or message.resolution.kind != "tombstone"):
            return

        def apply(reports: int) -> None:
            counted = message.model_copy(update={"reports": max(message.reports, reports)})
            self._write(counted)
            if counted.reports >= 3:
                if self._rereport is None:
                    raise RereportCallbackRequired("tombstone reopening requires a journal-backed callback; supply rereport=RereportJournal(journal) to Box")
                self._rereport(counted)
                self._write(counted.model_copy(update={"status": "pending", "resolution": None, "verdict": None, "reopen": True}))

        if self._rereport is None:
            apply(message.reports + 1)
        else:
            self._rereport.record(message, occurrence_id or f"report/{message.reports + 1}", apply)

    def record_recurrence(self, message: Message, occurrence_id: str, *, reopen: bool = False) -> None:
        journal = self._rereport.journal
        key = f"retro-recurrence/{message.id}/{occurrence_id}"
        history = journal.read()
        events = [event for event in history if event.key == key]
        if any(event.type == EventType.EFFECT_COMPLETION for event in events):
            return
        intent = next((event for event in events if event.type == EventType.EFFECT_INTENT), None)
        if intent is None:
            reserved = [event.body["recurrences"] for event in history if event.type == EventType.EFFECT_INTENT and (event.key or "").startswith(f"retro-recurrence/{message.id}/")]
            intent = journal.append(EventType.EFFECT_INTENT, {"recurrences": max([message.recurrences, *reserved]) + 1, "reopened": reopen}, key=key)
        body = intent.body
        if set(body) != {"recurrences", "reopened"} or type(body["recurrences"]) is not int or body["recurrences"] < 1 or type(body["reopened"]) is not bool:
            raise BoxError("invalid recurrence receipt; restore its journal-backed occurrence evidence")
        changes = {"recurrences": max(message.recurrences, body["recurrences"])}
        if body["reopened"]:
            changes.update(status="pending", resolution=None, verdict=None, reopen=True)
        self._write(message.model_copy(update=changes))
        journal.append(EventType.EFFECT_COMPLETION, {"result": dict(body)}, key=key)

    def confirmed_tombstones(self, policy=None) -> list[Message]:
        from clutch.config import BOX_POLICY_DEFAULTS
        from clutch.policy import policy_row

        rows = BOX_POLICY_DEFAULTS if policy is None else policy
        return [m for m in self.messages() if m.resolution is not None and m.resolution.kind == "tombstone" and rows[policy_row(m.message_class, m.bug_origin, m.has_repro)] == "confirmed"]

    def publish_storm_report(self, body: dict, count: int) -> tuple[str, bool]:
        return self.enqueue(
            message_class="failure_report",
            origin="storm-breaker/" + body["trip_id"],
            summary=(
                f"P0 storm breaker trip: signature {body['signature']}; trip {body['trip_id']}; "
                f"{count} occurrences in one-hour window; emitting stage "
                f"{body['emitting_stage']!r}, origin {body['emitting_origin']!r}"
            ),
            reason="storm breaker trip",
            occurrence_id="storm-report/" + body["trip_id"],
        )

    def record_verdict(self, id: str, verdict: Verdict) -> None:
        message = self.get(id)
        self._write(message.model_copy(update={"verdict": verdict}))

    def resolve(self, id: str, resolution: Resolution) -> None:
        message = self.get(id)
        if message.status == "resolved":
            raise BoxError(f"box id {id} is already resolved; its resolution stands and `clutch view status` shows it")
        self._write(message.model_copy(update={"status": "resolved", "resolution": resolution}))


class DecisionRecord(StrictModel):
    id: NonBlank
    kind: Literal["declined", "tombstone"]
    link: NonBlank
    reopen_after_days: Annotated[int, Field(ge=1)]
    reason_code: DeclineReasonCode | None = None


def record_path(id: str) -> Path:
    return Path(DECISIONS_DIR) / f"{id}.md"


def render_record(record: DecisionRecord, body: str) -> str:
    return f"---\n{yaml.safe_dump(record.model_dump(exclude_none=True), sort_keys=False)}---\n{body}"


def parse_record(text: str) -> tuple[DecisionRecord, str]:
    if not text.startswith("---\n"):
        raise BoxError("decision record missing YAML frontmatter")
    front, separator, body = text[4:].partition("\n---\n")
    if not separator:
        raise BoxError("decision record missing closing YAML fence")
    try:
        return DecisionRecord.model_validate(yaml.safe_load(front)), body
    except (yaml.YAMLError, ValidationError) as exc:
        raise BoxError(f"invalid decision record: {exc}") from exc


def read_registry(repo: Path) -> list[tuple[DecisionRecord, str]]:
    records = []
    for path in (repo / DECISIONS_DIR).glob("*.md"):
        try:
            records.append(parse_record(path.read_text()))
        except (OSError, BoxError) as exc:
            raise BoxError(f"invalid decision record {path}: {exc}; restore it from its last commit") from exc
    return sorted(records, key=lambda item: item[0].id)


def suggest(state_dir, fs, journal, summary, *, origin="session", occurrence_id=None):
    from clutch.runner import Refusal

    if not summary.strip():
        raise Refusal("blank summary", "pass the idea as one quoted argument", code="blank_summary")
    return Box(state_dir / BOX_DIR, fs, rereport=RereportJournal(journal)).enqueue(message_class="suggestion", origin=origin, summary=summary, occurrence_id=occurrence_id)


DEFAULT_EMBED_THRESHOLD = 0.85
DEFAULT_FTS_THRESHOLD = 0.5
DedupKind = Literal["suggestion_box", "impromptu", "roadmap"]
DedupMode = Literal["", "embedding", "fulltext"]


@dataclass(frozen=True)
class DedupCandidate:
    kind: DedupKind
    ref: str
    text: str
    state: str = "pending"


@dataclass(frozen=True)
class DedupHit:
    kind: DedupKind
    ref: str
    text: str
    score: float
    state: str = "pending"


@dataclass(frozen=True)
class DedupResult:
    outcome: Literal["found", "no_match", "unconfigured"]
    mode: DedupMode = ""
    hits: tuple[DedupHit, ...] = ()
    findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class SuggestOutcome:
    action: Literal["filed", "existing", "deduplicated", "candidates"]
    id: str | None = None
    created: bool = False
    duplicate_count: int = 0
    duplicate_sources: tuple[str, ...] = ()
    mode: DedupMode = ""
    hits: tuple[DedupHit, ...] = ()
    findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class SweepGroup:
    canonical_id: str
    duplicate_ids: tuple[str, ...]
    scores: tuple[float, ...]


@dataclass(frozen=True)
class SweepResult:
    mode: DedupMode
    groups: tuple[SweepGroup, ...]
    applied: int = 0
    findings: tuple[str, ...] = ()


async def _prepare_scores(texts, config, root, fs, exec_, env, threshold, fts_fallback):
    from clutch import index

    if threshold is not None and not 0 <= threshold <= 1:
        raise ValueError("Supply a threshold between 0 and 1")
    findings = ()
    if config is not None and config.index.embed:
        vectors = []
        for text in texts:
            vector, reason = await index.embed_text(config, root, text, fs=fs, exec_=exec_, env=env, length=len(vectors[0]) if vectors else None)
            if vector is None:
                findings = (f"embed_failed: {reason}",)
                break
            vectors.append(vector)
        else:
            return "embedding", DEFAULT_EMBED_THRESHOLD if threshold is None else threshold, vectors, findings
    return "fulltext" if fts_fallback else "", DEFAULT_FTS_THRESHOLD if threshold is None else threshold, None, findings


def _scores(texts, vectors, query, targets):
    from clutch import index

    if vectors is not None:
        return [index.cosine_similarity(vectors[query], vectors[i]) for i in targets]
    return index.bm25_scores(texts[query], [texts[i] for i in targets])


async def find_duplicates(
    summary: str,
    candidates: Sequence[DedupCandidate],
    *,
    config=None,
    root: Path | None = None,
    fs: FileSystem | None = None,
    exec_=None,
    env=None,
    threshold: float | None = None,
    limit: int = 5,
    fts_fallback: bool = True,
    exclude: Sequence[str] = (),
) -> DedupResult:
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Supply an integer limit from 1 to 50")
    rows = [c for c in candidates if c.ref not in exclude and c.text.strip()]
    texts = [summary, *(c.text for c in rows)]
    mode, cutoff, vectors, findings = await _prepare_scores(texts, config, root, fs, exec_, env, threshold, fts_fallback)
    if not mode:
        return DedupResult("no_match" if findings else "unconfigured", findings=findings)
    scores = _scores(texts, vectors, 0, range(1, len(texts)))
    hits = [DedupHit(c.kind, c.ref, c.text, score, c.state) for c, score in zip(rows, scores, strict=True) if score >= cutoff]
    hits.sort(key=lambda hit: (-hit.score, hit.kind, hit.ref))
    return DedupResult("found" if hits else "no_match", mode, tuple(hits[:limit]), findings)


async def find_statedb_duplicates(
    db,
    summary: str,
    *,
    project_id: str | None = None,
    config=None,
    root: Path | None = None,
    fs: FileSystem | None = None,
    exec_=None,
    env=None,
    threshold: float | None = None,
    limit: int = 5,
    include_merged: bool = False,
    exclude: Sequence[str] = (),
) -> DedupResult:
    rows = db.dedup_candidates(project_id=project_id, include_merged=include_merged)
    candidates = [DedupCandidate(r["kind"], r["ref"], r["text"], r["state"]) for r in rows]
    return await find_duplicates(summary, candidates, config=config, root=root, fs=fs, exec_=exec_, env=env, threshold=threshold, limit=limit, exclude=exclude)


async def suggest_with_dedup(
    state_dir,
    fs,
    journal,
    summary: str,
    *,
    origin: str = "session",
    occurrence_id: str | None = None,
    config=None,
    root: Path | None = None,
    exec_=None,
    env=None,
    threshold: float | None = None,
    limit: int = 5,
    duplicate_of: str | None = None,
    force: bool = False,
) -> SuggestOutcome:
    from clutch.runner import Refusal

    if not summary.strip():
        raise Refusal("blank summary", "pass the idea as one quoted argument", code="blank_summary")
    if duplicate_of is not None and force:
        raise Refusal("conflicting options", "choose either --duplicate-of or --force", code="conflicting_options")
    box = Box(state_dir / BOX_DIR, fs)
    if duplicate_of is not None:
        updated = box.record_duplicate(duplicate_of, source=occurrence_id or origin)
        return SuggestOutcome("deduplicated", updated.id, duplicate_count=updated.duplicate_count, duplicate_sources=tuple(updated.duplicate_sources))
    findings = ()
    if not force and config is not None and config.index.embed:
        candidates = [DedupCandidate("suggestion_box", m.id, m.summary) for m in box.pending()]
        result = await find_duplicates(summary, candidates, config=config, root=root, fs=fs, exec_=exec_, env=env, threshold=threshold, limit=limit, fts_fallback=False)
        findings = result.findings
        if result.outcome == "found":
            return SuggestOutcome("candidates", mode=result.mode, hits=result.hits, findings=findings)
    id_, created = suggest(state_dir, fs, journal, summary, origin=origin, occurrence_id=occurrence_id)
    return SuggestOutcome("filed" if created else "existing", id_, created, findings=findings)


async def _sweep(items, config, root, fs, exec_, env, threshold, fts_fallback, resolve):
    texts = [text for _, text in items]
    mode, cutoff, vectors, findings = await _prepare_scores(texts, config, root, fs, exec_, env, threshold, fts_fallback)
    if not mode:
        return SweepResult(mode, (), findings=findings)
    canonical = {}
    for i, (id_, _) in enumerate(items):
        scores = _scores(texts, vectors, i, canonical)
        # Insertion order breaks equal scores in favor of the earliest survivor.
        best = max(zip(canonical, scores, strict=True), key=lambda pair: pair[1], default=None)
        if best and best[1] >= cutoff:
            canonical[best[0]].append((id_, best[1]))
        else:
            canonical[i] = []

    groups = []
    applied = 0
    for i, matches in canonical.items():
        if not matches:
            continue
        target = items[i][0]
        ids, scores = zip(*matches, strict=True)
        groups.append(SweepGroup(target, ids, scores))
        if resolve:
            for dup in ids:
                resolve(target, dup, f"Grouped as duplicate of {target}", f"duplicate-{target}")
                applied += 1
    return SweepResult(mode, tuple(groups), applied, findings)


async def sweep_duplicates(
    box: Box, *, config=None, root: Path | None = None, fs: FileSystem | None = None, exec_=None, env=None, threshold: float | None = None, apply: bool = False, fts_fallback: bool = True
) -> SweepResult:
    def resolve(target, dup, rationale, link):
        box.record_duplicate(target, source=f"sweep:{dup}")
        box.record_verdict(dup, Verdict(verdict="declined", produced_by_spec_version="sweep", rationale=rationale, reason_code="already-covered"))
        box.resolve(dup, Resolution(kind="declined", link=link))

    items = [(m.id, m.summary) for m in box.pending()]
    return await _sweep(items, config, root, fs or box.fs, exec_, env, threshold, fts_fallback, resolve if apply else None)


async def sweep_statedb_duplicates(
    db,
    *,
    project_id: str | None = None,
    config=None,
    root: Path | None = None,
    fs: FileSystem | None = None,
    exec_=None,
    env=None,
    threshold: float | None = None,
    apply: bool = False,
    fts_fallback: bool = True,
) -> SweepResult:
    def resolve(target, dup, rationale, link):
        db.record_suggestion_box_duplicate(box_id=target, source=f"sweep:{dup}")
        db.resolve_suggestion_box_item(box_id=dup, state="declined", link=link, rationale=rationale, reason_code="already-covered")

    items = [(r["box_id"], r["summary"]) for r in db.list_suggestion_box(project_id=project_id, state="pending")]
    return await _sweep(items, config, root, fs, exec_, env, threshold, fts_fallback, resolve if apply else None)
