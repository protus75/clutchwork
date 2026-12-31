"""Artifact base model and stage result types."""

import re
from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from clutch.llm import AgentEffort, AgentTier

ARTIFACT_SCHEMA_VERSION = 1

Outcome = Literal[
    "ok",
    "already_satisfied",
    "invalid_artifact",
    "gate_failed",
    "premise_failed",
    "incomplete",
    "timeout",
    "infra_error",
    "budget_exceeded",
]
OUTCOMES: frozenset[str] = frozenset(get_args(Outcome))

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def major(version: str) -> int:
    return int(version.split(".")[0])


def _check_producing_run(value: str) -> None:
    from clutch.tickets import stem_findings

    stem, separator, sequence = value.rpartition("/")
    if not separator or not re.fullmatch(r"[0-9]+", sequence) or stem_findings(stem):
        raise ValueError("producing_run must be <ticket stem>/<nonnegative run sequence>")


def _check_integer_version(value, message):
    if type(value) is not int:
        raise ValueError(message)
    return value


def _check_ordered_members(entries, expected):
    if tuple(entry.member for entry in entries) != expected:
        raise ValueError(f"entries must contain exactly {expected}, in order")


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class FrozenModel(StrictModel):
    model_config = ConfigDict(frozen=True)


def is_repo_relative(value: str) -> bool:
    return bool(value.strip()) and not value.startswith("/") and ".." not in value.split("/") and "\\" not in value and "\0" not in value


class Finding(FrozenModel):
    code: NonBlank
    path: str | None = None
    line: Annotated[int, Field(ge=1)] | None = None
    message: NonBlank
    paved_road: NonBlank  # required: a finding that cannot say what to do instead fails gate-lint
    # A requisition_review finding names whether the spec or the authoring is at fault.
    kind: Literal["spec_gap", "authoring_error"] | None = None
    unit: str | None = None

    scope: Literal["systemic", "page"] | None = Field(default=None, exclude_if=lambda value: value is None)
    root_path: NonBlank | None = Field(default=None, exclude_if=lambda value: value is None)
    affected_count: Annotated[int, Field(ge=1)] | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def _validate_context(self) -> "Finding":
        if self.root_path is not None and self.scope is None:
            raise ValueError("supply page or systemic scope with root_path")
        if self.affected_count is not None and self.scope != "systemic":
            raise ValueError("use affected_count only with systemic scope")
        if self.unit is not None and self.kind != "spec_gap":
            raise ValueError("unit is non-null only for kind spec_gap")
        return self


class Harvest(FrozenModel):
    """The closed, ticket-plane record extracted from one failed run."""

    attempt: Annotated[int, Field(ge=0)]
    stage: Literal["implement", "check", "review", "merge"] | None
    terminal: str
    findings: list[Finding]
    reason: str | None
    diff_stat: str
    stage_log_tail: str
    events_tail: str
    wall_seconds: float | None
    usd: float | None
    run_record: str | None
    provider: str | None = None
    model: str | None = None
    usd_estimated: bool | None = None
    budget_capable: bool | None = None

    @field_validator("terminal")
    @classmethod
    def _terminal_state(cls, value: str) -> str:
        from clutch.journal import TERMINAL_STATES

        if value not in TERMINAL_STATES:
            raise ValueError(f"terminal {value!r} is not one of {sorted(TERMINAL_STATES)}")
        return value

    @model_validator(mode="after")
    def _reason_only_without_findings(self) -> "Harvest":
        if self.findings and self.reason is not None:
            raise ValueError("reason is set only when findings is empty")
        return self


class Artifact(FrozenModel):
    """Base of every stage-emitted artifact except the ticket."""

    artifact_schema_version: Annotated[int, Field(ge=0)] = ARTIFACT_SCHEMA_VERSION
    produced_by_spec_version: int
    produced_at_sha: NonBlank

    @field_validator("artifact_schema_version")
    @classmethod
    def _refuse_newer(cls, v: int) -> int:
        if v > ARTIFACT_SCHEMA_VERSION:
            raise ValueError(f"artifact_schema_version {v} is newer than this engine's {ARTIFACT_SCHEMA_VERSION}; upgrade clutch to a release that reads it")
        return v


@dataclass(frozen=True)
class Cost:
    tokens: int | None = None  # None when a cli stream reports no usage
    seconds: float = 0.0
    attempts: int = 0
    usd: float = 0.0
    provider: str | None = None  # None for non-LLM effects
    model: str | None = None


@dataclass(frozen=True)
class StageResult:
    outcome: Outcome
    artifact: Artifact | None
    findings: list[Finding]
    cost: Cost
    regate: bool | None = None

    def __post_init__(self) -> None:
        if self.outcome not in OUTCOMES:
            raise ValueError(f"outcome {self.outcome!r} is not one of {sorted(OUTCOMES)}")


def refused(findings: list[Finding], cost: Cost, artifact: Artifact | None = None) -> StageResult:
    return StageResult(outcome="gate_failed", artifact=artifact, findings=findings, cost=cost)


ReviewVerdictName = Literal["approve", "snag", "rma"]
DiagnosisVerdictName = Literal["retry", "escalate", "split", "reject", "abandon-human"]
DIAGNOSIS_VERDICTS = get_args(DiagnosisVerdictName)
DIAGNOSIS_MAX_LESSONS = 5
DIAGNOSIS_LESSON_CHARS = 300


class DiagnosisReply(FrozenModel):
    verdict: DiagnosisVerdictName
    lessons: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=DIAGNOSIS_LESSON_CHARS)]], Field(min_length=1, max_length=DIAGNOSIS_MAX_LESSONS)]
    trimmed_lessons: list[int] = []

    @model_validator(mode="before")
    @classmethod
    def _trim_lessons(cls, value):
        if not isinstance(value, dict):
            return value
        value = value.copy()
        trimmed = []
        lessons = value.get("lessons")
        if isinstance(lessons, list):
            lessons = lessons.copy()
            for index, lesson in enumerate(lessons):
                if isinstance(lesson, str) and len(text := lesson.strip()) > DIAGNOSIS_LESSON_CHARS:
                    prefix = text[:DIAGNOSIS_LESSON_CHARS]
                    boundary = next((i for i in range(len(prefix) - 1, -1, -1) if prefix[i].isspace()), None)
                    lessons[index] = (prefix if boundary is None else prefix[:boundary]).rstrip()
                    trimmed.append(index)
            value["lessons"] = lessons
        value["trimmed_lessons"] = trimmed
        return value


class Diagnosis(Artifact):
    stem: NonBlank
    attempt: Annotated[int, Field(ge=0)]
    terminal: str
    stage: str | None
    verdict: DiagnosisVerdictName
    lessons: list[str]
    mechanical: str | None
    trimmed_lessons: list[int] = []
    spec_version: NonBlank
    provider: str | None
    model: str | None


# clutch/specs/review.md's closed finding codes: `ticket` is the rma code, the rest are snag codes.
REVIEW_SNAG_CODES = frozenset({"logic", "acceptance", "scope", "leak"})


class ReviewVerdict(FrozenModel):
    """The review surface's model-facing reply (clutch/specs/review.md); the stage stamps provenance around it."""

    verdict: ReviewVerdictName
    summary: NonBlank
    findings: list[Finding]

    @model_validator(mode="after")
    def _findings_match_verdict(self) -> "ReviewVerdict":
        codes = {f.code for f in self.findings}
        if self.verdict == "approve" and self.findings:
            raise ValueError("approve carries an empty findings list; reply snag to block on a finding")
        if self.verdict == "snag" and not (codes and codes <= REVIEW_SNAG_CODES):
            raise ValueError(f"snag needs at least one finding, every code one of {sorted(REVIEW_SNAG_CODES)}")
        if self.verdict == "rma" and not (codes and codes <= {"ticket"}):
            raise ValueError("rma needs at least one finding, every code `ticket`")
        return self


class AuthorIdentity(FrozenModel):
    provider: NonBlank
    model: NonBlank
    tier: AgentTier


class GraphPanel(FrozenModel):
    member: AuthorIdentity
    approve: bool
    reason: NonBlank


class Expected(FrozenModel):
    expected_verdict: Literal["approve", "snag"]
    defect_class: Literal["logic", "hidden_info_leak", "acceptance_mismatch", "scope_escape", "none"]
    defect: str  # the planted defect in one sentence; empty for a clean fixture
    author: AuthorIdentity

    @model_validator(mode="after")
    def _clean_iff_approve(self) -> "Expected":
        clean = self.defect_class == "none"
        if clean != (self.expected_verdict == "approve") or (self.defect != "" if clean else not self.defect.strip()):
            raise ValueError("a clean fixture is defect_class none, verdict approve, empty defect; a planted one names its class, expects snag, and describes the defect")
        return self


REVIEW_BASELINE_REPORT = "review-baseline-report.json"
FiniteUSD = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class BaselineResult(FrozenModel):
    name: NonBlank
    expected: Expected
    outcome: Outcome
    verdict: ReviewVerdictName | None

    @model_validator(mode="after")
    def _scored(self):
        if (self.outcome == "ok") != (self.verdict is not None):
            raise ValueError("ok requires a scored verdict; other outcomes require null")
        return self


class GraphProblem(FrozenModel):
    id: NonBlank
    summary: NonBlank


class GraphTicket(FrozenModel):
    stem: NonBlank
    problem_id: NonBlank
    depends: list[NonBlank]
    goal: NonBlank


class AuthorGraph(FrozenModel):
    problems: Annotated[list[GraphProblem], Field(min_length=1)]
    tickets: Annotated[list[GraphTicket], Field(min_length=1)]

    @model_validator(mode="after")
    def _closed_graph(self):
        from clutch.tickets import stem_findings

        problems = [p.id for p in self.problems]
        stems = [t.stem for t in self.tickets]
        if len(set(problems)) != len(problems) or len(set(stems)) != len(stems):
            raise ValueError("problem ids and ticket stems must be unique")
        if {t.problem_id for t in self.tickets} != set(problems):
            raise ValueError("tickets must cover exactly the graph problems")
        edges = {t.stem: t.depends for t in self.tickets}
        for t in self.tickets:
            if stem_findings(t.stem) or len(t.depends) != len(set(t.depends)) or not set(t.depends) <= set(stems):
                raise ValueError("use valid stems and unique resolving dependencies")
        visiting, visited = set(), set()

        def visit(stem):
            if stem in visiting:
                raise ValueError("author graph must be acyclic")
            if stem in visited:
                return
            visiting.add(stem)
            for dep in edges[stem]:
                visit(dep)
            visiting.remove(stem)
            visited.add(stem)

        for stem in stems:
            visit(stem)
        return self


class BaselineRoute(FrozenModel):
    provider: NonBlank
    model: NonBlank


class BaselineSurface(FrozenModel):
    spec_major: Annotated[int, Field(ge=1)]
    rows: dict[AgentTier, BaselineRoute]

    @model_validator(mode="after")
    def _tiers(self):
        if set(self.rows) != set(get_args(AgentTier)):
            raise ValueError("identity requires all four tier rows")
        return self


class BaselineIdentity(FrozenModel):
    review: BaselineSurface
    author: BaselineSurface


class BaselineExercised(FrozenModel):
    surface: Literal["review"]
    tier: AgentTier
    effort: AgentEffort
    spec_version: NonBlank

    @field_validator("spec_version")
    @classmethod
    def _version(cls, value):
        if not re.fullmatch(r"[1-9][0-9]*\.[0-9]+", value):
            raise ValueError("use a major.minor spec version")
        return value


class ClassScore(FrozenModel):
    planted: Annotated[int, Field(ge=0)]
    caught: Annotated[int, Field(ge=0)]


class Unscored(FrozenModel):
    fixture: NonBlank
    outcome: Outcome


class BaselineScores(FrozenModel):
    planted: Annotated[int, Field(ge=0)]
    clean: Annotated[int, Field(ge=0)]
    catch_rate: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None
    known_bad_false_approve: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None
    clean_false_snag: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None
    by_class: dict[Literal["logic", "hidden_info_leak", "acceptance_mismatch", "scope_escape"], ClassScore]
    missed: list[NonBlank]
    false_snagged: list[NonBlank]
    unscored: list[Unscored]


class BaselineSignalBody(FrozenModel):
    signal: Literal["review_baseline"]
    verdict: Literal["GO", "NO_GO"]
    identity: BaselineIdentity
    exercised: BaselineExercised
    fixture_authors: list[AuthorIdentity]
    scores: BaselineScores


class BaselineSignal(FrozenModel):
    v: Literal[1]
    type: Literal["signal"]
    ts: NonBlank
    ticket: str | None
    key: str | None
    body: BaselineSignalBody

    @field_validator("v", mode="before")
    @classmethod
    def _integer_version(cls, value):
        return _check_integer_version(value, "signal v must be the integer 1")

    @field_validator("ts")
    @classmethod
    def _timestamp(cls, value):
        from datetime import datetime

        from clutch.journal import render_ts

        if render_ts(datetime.fromisoformat(value)) != value:
            raise ValueError("use the journal UTC timestamp rendering")
        return value


class ReviewBaselineReport(FrozenModel):
    schema_version: Literal[1]
    complete: bool
    cap_usd: Literal[5.0]
    spent_usd: FiniteUSD
    results: list[BaselineResult]
    scores: BaselineScores
    author_graph: AuthorGraph | None
    graph_panel: GraphPanel | None = None
    verdict_signal: BaselineSignal

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, value):
        return _check_integer_version(value, "schema_version must be the integer 1")

    @model_validator(mode="after")
    def _consistent(self):
        from eval.harness import GO_MIN_CLEAN, GO_MIN_DEFECTS, MAX_FALSE_SNAG_RATE, MIN_CATCH_RATE, score

        names = [r.name for r in self.results]
        if len(set(names)) != len(names):
            raise ValueError("fixture names must be unique")
        calculated = score(self.results)
        if self.scores.model_dump() != calculated or self.verdict_signal.body.scores.model_dump() != calculated:
            raise ValueError("report and signal scores must equal results")
        complete = self.scores.planted >= GO_MIN_DEFECTS and self.scores.clean >= GO_MIN_CLEAN and all(r.verdict is not None for r in self.results) and self.author_graph is not None
        if self.complete != complete:
            raise ValueError("complete requires the GO floors, every verdict, and a completed graph")
        body = self.verdict_signal.body
        authors = sorted({r.expected.author for r in self.results}, key=lambda a: (a.provider, a.model, a.tier))
        if body.fixture_authors != authors:
            raise ValueError("signal fixture authors must match the results")
        if major(body.exercised.spec_version) != body.identity.review.spec_major:
            raise ValueError("exercised review spec major must match identity")
        reviewer = body.identity.review.rows[body.exercised.tier]
        if any((a.provider, a.model) == (reviewer.provider, reviewer.model) for a in authors):
            raise ValueError("fixture author must differ from reviewer")
        if body.verdict == "GO" and (not self.complete or self.scores.catch_rate < MIN_CATCH_RATE or self.scores.clean_false_snag > MAX_FALSE_SNAG_RATE):
            raise ValueError("GO requires complete evidence and passing numerical boundaries")
        return self
