"""Host config loader: one config.yaml, validated fail-closed.

Defaulting is fail-closed: a shipped default applies only when a key is ABSENT; an
explicit null anywhere is refused before validation, so `X | None` fields below mean
"unset", never "null was written".
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal, get_args

import yaml
from pydantic import BaseModel, Field, PositiveInt, ValidationError, ValidationInfo, field_validator, model_validator

from clutch.artifacts import NonBlank, StrictModel, is_repo_relative
from clutch.llm import AgentTier
from clutch.seams import FileSystem

SCHEMA_VERSION = 1
# Diff budget: sized so every rendered review prompt fits the serving provider's bound.
DIFF_BUDGET_INSERTED = 1_500

Severity = Literal["hard", "soft"]
SpikeKind = Literal["override", "rework", "gate-failure", "integration-red", "reject", "premise-failed", "infra-error", "flake", "escape"]
Trigger = Literal["always"] | list[str]
BoxRow = Literal[
    "failure_report",
    "retro_finding",
    "override_report",
    "suggestion",
    "bug_report_self_diagnosed",
    "bug_report_player_repro",
    "bug_report_player_no_repro",
    "roadmap_row",
]
StartState = Literal["draft", "confirmed"]
# Strict mode would refuse a YAML string for a Path; paths are the one sanctioned coercion.
PathField = Annotated[Path, Field(strict=False)]
Argv = Annotated[list[str], Field(min_length=1)]
Count = Annotated[int, Field(ge=1)]

# Policy table.
BOX_POLICY_DEFAULTS: dict[str, StartState] = {
    "failure_report": "draft",
    "retro_finding": "draft",
    "override_report": "draft",
    "suggestion": "draft",
    "bug_report_self_diagnosed": "draft",
    "bug_report_player_repro": "draft",
    "bug_report_player_no_repro": "draft",
    "roadmap_row": "confirmed",
}


class ConfigError(Exception):
    """config.yaml is unreadable or invalid; `key` is the dotted path of the (first) bad key."""

    def __init__(self, path: Path, key: str | None, message: str) -> None:
        super().__init__(f"{path}: {key}: {message}" if key else f"{path}: {message}")
        self.path = path
        self.key = key


class ModelsByTier(StrictModel):
    low: str
    medium: str
    high: str
    max: str


class Limits(StrictModel):
    concurrency: Count
    est_cost_per_call_usd: Annotated[float, Field(ge=0)] | None = None
    quota_window_minutes: Count = 60


class Provider(StrictModel):
    name: str
    kind: Literal["api", "cli"]
    auth: str | None = None
    base_url: str | None = None
    package: str | None = None  # a `cli` provider's pnpm package: the preflight reads its latest release
    models_by_tier: ModelsByTier
    limits: Limits

    @model_validator(mode="after")
    def _cli_declares_its_package(self) -> "Provider":
        if self.kind == "cli" and not self.package:
            from clutch.providers import ADAPTERS

            adapter = ADAPTERS.get(self.name)
            if adapter is not None and adapter.PACKAGE is None:
                return self
            raise ValueError(f"cli provider {self.name!r} declares no `package`; name its pnpm package (provider preflight)")
        return self


class Candidate(StrictModel):
    provider: str
    model: str | None = None  # absent: the provider's models_by_tier[tier] serves


PanelCombine = Literal["findings-union", "majority-verdict", "best-of-n"]
PANEL_SURFACES = {
    "findings-union": ("review", "requisition_review"),
    "majority-verdict": ("diagnose", "triage", "review_visual"),
    "best-of-n": ("implement",),
}


class Panel(StrictModel):
    size: Annotated[int, Field(ge=1, le=3)]
    combine: PanelCombine


class Route(StrictModel):
    tier: AgentTier
    surface: str
    candidates: Annotated[list[Candidate], Field(min_length=1)]
    kinds: Annotated[list[str], Field(min_length=1)] | None = None
    panel: Panel | None = None

    @field_validator("kinds")
    @classmethod
    def _known_kinds(cls, value):
        from clutch.tickets import KINDS

        if value is not None and any(kind not in KINDS for kind in value):
            raise ValueError(f"kinds must be drawn from {', '.join(KINDS)}")
        return value


class MechanicalCheck(StrictModel):
    code: str
    argv: Argv
    trigger: Trigger
    severity: Severity
    results: str | None = None
    coverage: str | None = None
    flake_coverage_argv: Argv | None = None
    soft_budget_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    hard_budget_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    slow_test_seconds: Annotated[float, Field(gt=0)] = 1.0
    slow_test_limit: Count = 100

    @field_validator("flake_coverage_argv")
    @classmethod
    def _flake_coverage_requires_coverage(cls, value: list[str] | None, info: ValidationInfo) -> list[str] | None:
        if value is not None and info.data.get("coverage") is None:
            raise ValueError("flake_coverage_argv requires coverage")
        return value

    @field_validator("results", "coverage")
    @classmethod
    def _results_path(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None and (not is_repo_relative(value)):
            raise ValueError(f"{info.field_name} must be a worktree-relative file path")
        return value


class AutofixCommand(StrictModel):
    code: str
    argv: Argv
    files: Annotated[list[str], Field(min_length=1)]


class TicketLintCheck(StrictModel):
    code: NonBlank
    argv: Argv


class CoverageMap(StrictModel):
    argv: Argv
    report: str

    @field_validator("report")
    @classmethod
    def _report_path(cls, value: str, info: ValidationInfo) -> str:
        return MechanicalCheck._results_path(value, info)


class Review(StrictModel):
    diff_budget_inserted: PositiveInt = DIFF_BUDGET_INSERTED
    coverage_map: CoverageMap | None = None
    autofix: list[AutofixCommand] = []
    mechanical: list[MechanicalCheck] = []
    ticket_lint: list[TicketLintCheck] = []
    gate_severity: dict[str, Severity] = {}


class RegenerateStrategy(StrictModel):
    paths: Annotated[list[str], Field(min_length=1)]
    strategy: Literal["regenerate"]
    argv: Argv


class UnionStrategy(StrictModel):
    paths: Annotated[list[str], Field(min_length=1)]
    strategy: Literal["union"]


class Merge(StrictModel):
    safety_checks: list[str] = []
    strategies: list[Annotated[RegenerateStrategy | UnionStrategy, Field(discriminator="strategy")]] = []


class Parallel(StrictModel):
    enabled: bool = False
    max_runs: Count = 2
    shared_paths: list[str] = []

    @field_validator("shared_paths")
    @classmethod
    def _shared_paths(cls, paths: list[str]) -> list[str]:
        if any(not is_repo_relative(path) for path in paths):
            raise ValueError("shared_paths entries must be repo-relative paths")
        return paths


class Scheduler(StrictModel):
    max_unmerged: Count = 2
    parallel: Parallel = Parallel()


class Caps(StrictModel):
    diagnosis: Count = 3
    retry: Count = 3
    premise_bounce: Count = 1
    infra: Count = 3
    attempts: Count = 5
    quarantine: Count = 5
    supervise: Count = 2


class CircuitBreaker(StrictModel):
    k: Count = 3
    cooldown_minutes: Count = 10


class Drain(StrictModel):
    max_runtime_hours: Count = 12
    max_ticket_minutes: Count = 90


class RetroMerges(StrictModel):
    enabled: bool = True
    every: Count = 25


class RetroSettled(StrictModel):
    enabled: bool = True
    every: Count = 40


class RetroSpikes(StrictModel):
    enabled: bool = True
    count: Count = 5
    kinds: Annotated[list[SpikeKind], Field(min_length=1)] = Field(default_factory=lambda: list(get_args(SpikeKind)))


class Retro(StrictModel):
    enabled: bool = True
    test_timing: bool = True
    coverage: bool = True
    merges: RetroMerges = RetroMerges()
    settled: RetroSettled = RetroSettled()
    spikes: RetroSpikes = RetroSpikes()


class Calibration(StrictModel):
    every: Count = 100


class Package(StrictModel):
    argv: Argv
    kept: str


class Release(StrictModel):
    publish: bool = False
    pypi_token: str = "UV_PUBLISH_TOKEN"
    packages: list[Package] = []
    pre_build: list[Argv] = []


class Roadmap(StrictModel):
    ahead: Count = 2  # open roadmap tickets authored ahead


class Evidence(StrictModel):
    warn_gb: Count = 20


MetaKind = Literal["doc", "guide", "spec", "test", "fixture", "plan", "rule"]


class MetaPath(StrictModel):
    root: Annotated[str, Field(min_length=1)]
    kind: MetaKind


class Meta(StrictModel):
    paths: list[MetaPath] = []


class Index(StrictModel):
    embed: Argv | None = None
    implement_hint: bool = False


class Backup(StrictModel):
    remote: NonBlank = "gdrive:clutch-training"
    project: NonBlank | None = None
    rclone_config: PathField | None = None

    @field_validator("rclone_config", mode="before")
    @classmethod
    def _nonblank_path(cls, value):
        if isinstance(value, str) and not value.strip():
            raise ValueError("supply a nonblank rclone config path")
        return value


class TrainingData(StrictModel):
    enabled: bool = False
    exclude: list[Annotated[str, Field(min_length=1)]] = []

    def require_enabled(self) -> None:
        if not self.enabled:
            raise ValueError("set training_data.enabled: true; only attempts after that carry a diff")


_TRAINING_EXCLUDE = (".env*", "*.pem", "*.key", "id_*")


def training_exclude(training_data) -> list[str]:
    """Fixed globs plus the host's; a plain function because serve hands stages a field-only ConfigSnapshot."""
    return list(dict.fromkeys((*_TRAINING_EXCLUDE, *training_data.exclude)))


class Graphics(StrictModel):
    judge_samples: Annotated[int, Field(ge=1, le=3)] = 1


class Config(StrictModel):
    schema_version: int
    state_dir: PathField
    worktree_root: PathField | None = None
    providers: Annotated[list[Provider], Field(min_length=1)]
    routing: Annotated[list[Route], Field(min_length=1)]
    snapshot_merged_limit: Annotated[int, Field(ge=0)] = 20
    snapshot_resolved_box_limit: Annotated[int, Field(ge=0)] = 20
    snapshot_steps_limit: Annotated[int, Field(ge=0)] = 20
    routing_default_tier: AgentTier = "medium"
    review: Review
    merge: Merge
    release: Release = Release()
    roadmap: Roadmap = Roadmap()
    evidence: Evidence = Evidence()
    backup: Backup = Backup()
    training_data: TrainingData = TrainingData()
    meta: Meta = Meta()
    index: Index = Index()
    scheduler: Scheduler = Scheduler()
    caps: Caps = Caps()
    circuit_breaker: CircuitBreaker = CircuitBreaker()
    drain: Drain = Drain()
    retro: Retro = Retro()
    calibration: Calibration = Calibration()
    graphics: Graphics = Graphics()
    engine_plane_safety_inventory: list[str]  # no shipped default: absence fails closed
    box_policy: dict[BoxRow, StartState] = Field(default_factory=lambda: dict(BOX_POLICY_DEFAULTS))
    notify: Argv | None = None
    report_inbox: PathField | None = None
    prompts_dir: PathField | None = None
    context_files: list[PathField] = []
    ask_notes: str | None = None

    @field_validator("notify")
    @classmethod
    def _notify_argv(cls, argv: list[str] | None) -> list[str] | None:
        if argv is not None and (not argv[0].strip() or any("\0" in part for part in argv)):
            raise ValueError("notify needs a nonblank executable and NUL-free argv strings; set an argv list")
        return argv

    @field_validator("box_policy")
    @classmethod
    def _box_policy_defaults(cls, rows: dict[str, StartState]) -> dict[str, StartState]:
        return {**BOX_POLICY_DEFAULTS, **rows}

    @model_validator(mode="after")
    def _resolve_paths(self, info: ValidationInfo) -> "Config":
        base: Path = info.context["base"]
        if self.backup.rclone_config is not None:
            self.backup.rclone_config = base / self.backup.rclone_config.expanduser()
        self.state_dir = base / self.state_dir
        self.worktree_root = base / self.worktree_root if self.worktree_root else self.state_dir / "worktrees"
        if self.report_inbox is not None:
            self.report_inbox = base / self.report_inbox
        if self.prompts_dir is not None:
            self.prompts_dir = base / self.prompts_dir
        return self


@dataclass(frozen=True, slots=True)
class ConfigSnapshot:
    """Detached field-attribute view of a validated config record."""

    _fields: Mapping[str, Any]

    def __getattr__(self, name: str) -> Any:
        try:
            return self._fields[name]
        except KeyError:
            raise AttributeError(name) from None


def snapshot_config(config: Config) -> ConfigSnapshot:
    """Capture every validated field without running parsing, defaults, or validators again."""

    def freeze(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return ConfigSnapshot(MappingProxyType({name: freeze(getattr(value, name)) for name in type(value).model_fields}))
        if isinstance(value, dict):
            return MappingProxyType({key: freeze(item) for key, item in value.items()})
        if isinstance(value, list):
            return tuple(freeze(item) for item in value)
        return value

    return freeze(config)


def load_config(config_path: Path | None, *, cwd: Path) -> Config:
    """Load the `--config` path, else `config.yaml` at the invocation cwd (the checkout root)."""
    path = config_path if config_path is not None else Path(cwd) / "config.yaml"
    try:
        text = path.read_text()
    except FileNotFoundError:
        raise ConfigError(path, None, "config file not found; create config.yaml at the checkout root or pass --config <path>") from None
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(path, None, f"invalid YAML (safe_load only; no tags): {e}") from None
    if not isinstance(raw, dict):
        raise ConfigError(path, None, "top level must be a mapping of config keys")
    _check_schema_version(path, raw)
    if (null_key := _find_null(raw, "")) is not None:
        raise ConfigError(path, null_key, "explicit null is refused; omit the key to take its shipped default, or set a value")
    try:
        cfg = Config.model_validate(raw, context={"base": path.parent})
    except ValidationError as e:
        raise _from_validation(path, e) from None
    _check_references(path, cfg)
    return cfg


class _CandidatePath(Path):
    """Let the real loader read an unpublished candidate at the original config base."""

    text: str

    def read_text(self, *args, **kwargs) -> str:
        return self.text


def load_config_text(text: str, *, path: Path, cwd: Path) -> Config:
    source = _CandidatePath(path)
    source.text = text
    return load_config(source, cwd=cwd)


def migrate_config(config_path: Path | None, *, cwd: Path, fs: FileSystem) -> bool:
    """Validate before publishing an exact-byte backup and the sole supported 0->1 edit."""
    path = config_path if config_path is not None else Path(cwd) / "config.yaml"
    try:
        original = path.read_bytes()
    except OSError as exc:
        raise ConfigError(path, None, f"cannot read config file: {exc}; create config.yaml or pass --config <path>") from None
    try:
        # Keep the BOM in the text so YAML marks still address the original bytes.
        text = original.decode("utf-8")
        raw = yaml.safe_load(text)
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        tokens = list(yaml.scan(text))
    except (ValueError, yaml.YAMLError) as exc:
        raise ConfigError(path, None, f"invalid YAML: {exc}; repair the selected config and retry config migrate") from None
    if not isinstance(raw, dict):
        raise ConfigError(path, None, "top level must be a mapping of config keys; repair the selected config and retry config migrate")
    if "schema_version" not in raw:
        raise ConfigError(path, "schema_version", "missing required key; supply explicit schema_version: 0 or 1 and retry config migrate")
    version = raw["schema_version"]
    if type(version) is not int or version < 0:
        raise ConfigError(path, "schema_version", f"must be a non-negative integer, got {version!r}; supply the required integer version and retry config migrate")
    if version > SCHEMA_VERSION:
        _check_schema_version(path, raw)
    candidate = text
    if version == 0:
        entries = [(key, value) for key, value in node.value if isinstance(key, yaml.ScalarNode) and key.value == "schema_version"]
        scalars = [
            token
            for token in tokens
            if isinstance(token, yaml.tokens.ScalarToken)
            and len(entries) == 1
            and entries[0][0].end_mark.index <= token.start_mark.index
            and entries[0][1].start_mark.index <= token.start_mark.index
            and token.end_mark.index == entries[0][1].end_mark.index
        ]
        if len(scalars) != 1:
            raise ConfigError(path, "schema_version", "version must be one explicit scalar, without duplicate keys or aliases; repair schema_version and retry config migrate")
        scalar = scalars[0]
        start, end = scalar.start_mark.index, scalar.end_mark.index
        if scalar.style in ("'", '"'):
            start, end = start + 1, end - 1
        elif scalar.style in ("|", ">"):
            # Block indicators, header comments, indentation and line endings are formatting.
            start += len(text[start:end].splitlines(keepends=True)[0])
            while start < end and text[start].isspace():
                start += 1
            while end > start and text[end - 1].isspace():
                end -= 1
        candidate = text[:start] + str(SCHEMA_VERSION) + text[end:]
    try:
        load_config_text(candidate, path=path, cwd=cwd)
    except ConfigError as exc:
        exc.args = (f"{exc}; repair the selected config and retry config migrate",)
        raise
    if version == SCHEMA_VERSION:
        return False
    fs.write(path.with_name(path.name + ".bak"), original)
    fs.write(path, candidate.encode("utf-8"))
    return True


def _check_schema_version(path: Path, raw: dict[str, Any]) -> None:
    # Runs before full validation so a newer config's new keys report as "newer", not "unknown key".
    if "schema_version" not in raw:
        raise ConfigError(path, "schema_version", f"missing required key; this engine reads schema_version: {SCHEMA_VERSION}")
    version = raw["schema_version"]
    if type(version) is not int or version < 0:
        raise ConfigError(path, "schema_version", f"must be a non-negative integer, got {version!r}")
    if version > SCHEMA_VERSION:
        raise ConfigError(
            path,
            "schema_version",
            f"{version} is newer than this engine's {SCHEMA_VERSION}; upgrade clutch to a release that reads it",
        )
    if version < SCHEMA_VERSION:
        raise ConfigError(
            path,
            "schema_version",
            f"{version} is older than this engine's {SCHEMA_VERSION}; run `clutch config migrate` to migrate it (the 0->1 step only rewrites schema_version to 1, every other key unchanged)",
        )


def _find_null(node: Any, prefix: str) -> str | None:
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for k, v in items:
        key = f"{prefix}.{k}" if prefix else str(k)
        if v is None:
            return key
        if (found := _find_null(v, key)) is not None:
            return found
    return None


def _from_validation(path: Path, e: ValidationError) -> ConfigError:
    lines = []
    for err in e.errors():
        key = ".".join(str(part) for part in err["loc"] if part != "[key]")
        msg = {
            "missing": "missing required key",
            "extra_forbidden": f"unknown key (not in the schema_version {SCHEMA_VERSION} schema)",
        }.get(err["type"], err["msg"])
        lines.append((key, msg))
    first_key, first_msg = lines[0]
    rest = "".join(f"\n  {key}: {msg}" for key, msg in lines[1:])
    return ConfigError(path, first_key, first_msg + rest)


def _check_references(path: Path, cfg: Config) -> None:
    retro = cfg.retro
    if retro.enabled and not (retro.merges.enabled or retro.settled.enabled or retro.spikes.enabled):
        raise ConfigError(path, "retro.enabled", "no automatic triggers are enabled; enable a trigger or set retro.enabled: false")
    if len(retro.spikes.kinds) != len(set(retro.spikes.kinds)):
        raise ConfigError(path, "retro.spikes.kinds", "duplicate spike kinds; list each kind once")
    for i, entry in enumerate(cfg.review.mechanical):
        for field in ("slow_test_seconds", "slow_test_limit", "soft_budget_seconds", "hard_budget_seconds"):
            if field in entry.model_fields_set and entry.results is None:
                raise ConfigError(path, f"review.mechanical.{i}.{field}", f"{field} requires results on the same entry; declare results")
        if entry.soft_budget_seconds is not None and entry.hard_budget_seconds is not None and entry.hard_budget_seconds < entry.soft_budget_seconds:
            raise ConfigError(path, f"review.mechanical.{i}.hard_budget_seconds", "hard budget must be at least the soft budget")
        if entry.coverage is not None and entry.results is None:
            raise ConfigError(path, f"review.mechanical.{i}.coverage", "coverage requires results on the same entry; declare results")
    kinds = {p.name: p.kind for p in cfg.providers}
    for i, route in enumerate(cfg.routing):
        if route.panel is not None and route.surface not in PANEL_SURFACES[route.panel.combine]:
            raise ConfigError(path, f"routing.{i}.panel.combine", f"{route.panel.combine!r} does not fit surface {route.surface!r}; choose a combiner for this surface")
    # Before the api refusal: routing Implement to api stays wrong after the api client ships.
    for i, route in enumerate(cfg.routing):
        for j, cand in enumerate(route.candidates):
            if route.surface == "implement" and kinds.get(cand.provider, "cli") != "cli":
                raise ConfigError(
                    path,
                    f"routing.{i}.candidates.{j}.provider",
                    f"implement must be served by a kind: cli provider ({cand.provider!r} is {kinds[cand.provider]}); an api provider returns text and cannot edit the worktree",
                )
    for i, provider in enumerate(cfg.providers):
        if provider.kind == "api":
            raise ConfigError(
                path,
                f"providers.{i}.kind",
                "kind: api is refused until the api client ships; use kind: cli",
            )
    declared = {p.name for p in cfg.providers}
    for i, route in enumerate(cfg.routing):
        for j, cand in enumerate(route.candidates):
            if cand.provider not in declared:
                raise ConfigError(
                    path,
                    f"routing.{i}.candidates.{j}.provider",
                    f"{cand.provider!r} is not a declared provider; declare it under providers or use one of {sorted(declared)}",
                )
    if cfg.caps.retry > cfg.caps.diagnosis:
        raise ConfigError(
            path,
            "caps.retry",
            f"{cfg.caps.retry} exceeds caps.diagnosis ({cfg.caps.diagnosis}); set retry at or below it",
        )
