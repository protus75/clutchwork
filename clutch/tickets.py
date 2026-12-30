"""Ticket contract and runner intake.

At invocation, intake lints every pending hand-authored
`tickets/<stem>/ticket.md` and ticket-plane-commits the clean ones, one commit per stem.
"""

import ast
import re
import shlex
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from clutch.artifacts import Finding, NonBlank, is_repo_relative
from clutch.covgate import GateInvalid, parse_gate
from clutch.gates import ENGINE_GATE_CODES
from clutch.git import Git, NothingToCommit
from clutch.journal import EventType, Journal
from clutch.llm import AgentEffort, AgentTier
from clutch.seams import ExecutableNotFound, FileSystem

TICKETS_DIR = "tickets"
TICKET_FILE = "ticket.md"
RUN_FILE = "run.md"
REVIEW_FILE = "review.md"
CHECKS_FILE = "checks.json"
DIAGNOSIS_FILE = "diagnosis.json"
REWORK_FILE = "rework.md"
HARVEST_FILE = "harvest.json"
STEM = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
RESERVED_STEMS = frozenset({"decisions", "retro"})  # sibling dirs that match the stem regex
INTAKE_SIGNAL = "ticket_intake"
CODE = "ticket_schema"
TEST_FIXTURE_DIRS = frozenset({"tests", "test", "fixtures", "fixture"})

Priority = Literal["P0", "P1", "P2", "P3"]
PRIORITIES = get_args(Priority)
Kind = Literal["feature", "bug", "chore", "graphics"]
KINDS = get_args(Kind)
Source = Annotated[str, StringConstraints(pattern=r"^(human|seed|box:[a-z][a-z0-9_]*)$")]


class GateBypass(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    code: NonBlank
    reason: NonBlank

    @field_validator("code")
    @classmethod
    def _known_code(cls, v: str) -> str:
        if v not in ENGINE_GATE_CODES:
            raise ValueError(f"{v!r} is not a gate code; use one of {sorted(ENGINE_GATE_CODES)}")
        return v


class Frontmatter(BaseModel):
    """The closed frontmatter list: only fields the scheduler, a gate, or authoring/triage policy reads."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    state: Literal["draft", "confirmed", "rejected", "merged"]
    source: Source
    priority: Priority
    kind: Kind
    agent_tier: AgentTier = "medium"
    agent_effort: AgentEffort = "medium"
    gate_bypass: list[GateBypass] = Field(default_factory=list)


REQUIRED_SECTIONS = (
    "Depends on",
    "Context",
    "Goal / Why",
    "Boundary contract",
    "Scope in / Scope out",
    "Scope fence",
    "Acceptance criteria",
    "Verification",
    "Definition of rejected",
    "Time budget",
)
OPTIONAL_SECTIONS = ("Runs before", "On-demand", "Regression", "Render")
SECTIONS = REQUIRED_SECTIONS + OPTIONAL_SECTIONS
BANNED_ADJECTIVES = re.compile(r"\b(improved|better|cleaner)\b", re.IGNORECASE)
_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_HEADING = re.compile(r"^## (.+?)\s*$")
_ITEM = re.compile(r"^(?:-|\d+\.)\s+(.*)$")
_BUDGET = re.compile(r"^(expected|stuck):\s*(\d+)m$")


@dataclass(frozen=True)
class Ticket:
    stem: str
    frontmatter: Frontmatter
    sections: Mapping[str, str]
    depends: tuple[str, ...]
    context: tuple[str, ...]
    on_demand: tuple[str, ...]
    scope_fence: tuple[str, ...]
    verification: tuple[tuple[str, ...], ...]
    expected_minutes: int
    stuck_minutes: int
    runs_before: tuple[str, ...] = ()
    regression: tuple[str, ...] = ()
    carries: tuple[str, ...] = ()


def in_fence(path: str, prefixes: Sequence[str]) -> bool:
    return any(path == p or path.startswith(p if p.endswith("/") else p + "/") for p in prefixes)


def runs_alone(ticket: Ticket) -> bool:
    return any(bypass.code == "scope_fence" for bypass in ticket.frontmatter.gate_bypass)


def fences_overlap(a: Ticket, b: Ticket, shared: Sequence[str], rerun: Collection[str]) -> bool:
    allowed = () if runs_alone(a) or runs_alone(b) or a.stem in rerun or b.stem in rerun else shared
    left = [path for path in a.scope_fence if not in_fence(path, [f"{TICKETS_DIR}/{a.stem}"])]
    right = [path for path in b.scope_fence if not in_fence(path, [f"{TICKETS_DIR}/{b.stem}"])]
    for x in left:
        for y in right:
            if in_fence(x, [y]):
                deeper = x
            elif in_fence(y, [x]):
                deeper = y
            elif in_fence(x, [TICKETS_DIR]):
                deeper = x
            elif in_fence(y, [TICKETS_DIR]):
                deeper = y
            else:
                continue
            if not in_fence(deeper, allowed):
                return True
    return False


class TicketInvalid(Exception):
    def __init__(self, findings: list[Finding]) -> None:
        super().__init__("; ".join(f.message for f in findings))
        self.findings = findings


class IntakeRefused(Exception):
    """Intake as a whole cannot commit safely; nothing was committed."""

    def __init__(self, finding: Finding) -> None:
        super().__init__(f"{finding.message} -- {finding.paved_road}")
        self.finding = finding


def ticket_path(stem: str) -> str:
    return f"{TICKETS_DIR}/{stem}/{TICKET_FILE}"


def artifact_path(stem: str, name: str) -> str:
    return f"{TICKETS_DIR}/{stem}/{name}"


def harvest_path(stem: str, attempt: int) -> str:
    return f"{TICKETS_DIR}/{stem}/attempts/{attempt}/{HARVEST_FILE}"


def stem_findings(stem: str) -> list[Finding]:
    path = f"{TICKETS_DIR}/{stem}/"
    if not STEM.fullmatch(stem):
        return [_f(f"stem {stem!r} does not match {STEM.pattern}", "rename the ticket dir to lowercase kebab-case, 2-64 characters, starting with a letter or digit", path)]
    if stem in RESERVED_STEMS:
        return [_f(f"stem {stem!r} is a reserved tickets/ sibling dir", f"pick a stem other than {sorted(RESERVED_STEMS)}", path)]
    return []


def _f(message: str, road: str, path: str | None = None) -> Finding:
    return Finding(code=CODE, path=path, message=message, paved_road=road)


# --- parse --------------------------------------------------------------------------------------


def split_frontmatter(text: str) -> tuple[str, str] | None:
    m = _FRONTMATTER.match(text)
    return (m.group(1), text[m.end() :]) if m else None


@dataclass(frozen=True)
class TolerantTicket:
    frontmatter: dict[str, object]
    depends: tuple[str, ...]
    expected_minutes: int | None


def read_tolerant(text: str) -> TolerantTicket:
    split = split_frontmatter(text)
    data = None
    if split:
        try:
            data = yaml.safe_load(split[0])
        except yaml.YAMLError, RecursionError, ValueError:
            pass
    sections, _ = _sections(split[1] if split else text, "")
    deps, _ = _bullets(sections.get("Depends on", ""), "Depends on", "")
    if deps == ["none"]:
        deps = []
    budget, _ = _bullets(sections.get("Time budget", ""), "Time budget", "")
    expected = None
    for item in budget:
        match = _BUDGET.match(item)
        if match and match[1] == "expected":
            try:
                expected = int(match[2])
            except ValueError:
                pass
            break
    return TolerantTicket(data if isinstance(data, dict) else {}, tuple(deps), expected)


def _load_frontmatter(raw: str, path: str) -> tuple[dict | None, list[Finding]]:
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        return None, [_f(f"frontmatter is not valid YAML: {e}", "fix the YAML between the `---` fences", path)]
    if not isinstance(data, dict):
        return None, [_f("frontmatter is not a YAML mapping", "write `key: value` lines between the `---` fences", path)]
    return data, []


def _sections(body: str, path: str) -> tuple[dict[str, str], list[Finding]]:
    sections: dict[str, list[str]] = {}
    findings = []
    current: list[str] | None = None
    fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and (m := _HEADING.match(line)):
            name = m.group(1)
            if name not in SECTIONS:
                findings.append(_f(f"unknown body section `## {name}`", f"use only the allowed sections: {', '.join(SECTIONS)}", path))
            elif name in sections:
                findings.append(_f(f"duplicate body section `## {name}`", "merge the two into one section", path))
            current = sections.setdefault(name, [])
            continue
        if current is not None:
            current.append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}, findings


def _bullets(text: str, name: str, path: str) -> tuple[list[str], list[Finding]]:
    items, findings = [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line.startswith("- "):
            findings.append(_f(f"`## {name}` line {line.strip()!r} is not a `- ` bullet", f"write `## {name}` as one `- ` bullet per entry", path))
            continue
        items.append(line[2:].strip().strip("`").strip())
    return items, findings


def _fenced_commands(text: str, name: str, path: str) -> tuple[list[tuple[str, ...]], list[str], list[Finding]]:
    """One fenced block of argv-parseable commands; returns (commands, the lines outside the fence, findings)."""
    road = f"put the commands in ONE ``` fenced block under `## {name}`, one argv command per line, no shell syntax"
    lines = text.splitlines()
    opens = [i for i, line in enumerate(lines) if line.strip().startswith("```")]
    if len(opens) != 2:
        return [], [], [_f(f"`## {name}` needs exactly one fenced command block", road, path)]
    commands, findings = [], []
    for line in lines[opens[0] + 1 : opens[1]]:
        if not line.strip():
            continue
        try:
            argv = shlex.split(line, posix=True)
        except ValueError as e:
            findings.append(_f(f"`## {name}` command {line!r} is not argv-parseable: {e}", road, path))
            continue
        if not argv or not argv[0].strip():
            findings.append(_f(f"`## {name}` command has no executable", road, path))
            continue
        commands.append(tuple(argv))
    if not commands and not findings:
        findings.append(_f(f"`## {name}` fenced block holds no command", road, path))
    outside = [line for i, line in enumerate(lines) if not opens[0] <= i <= opens[1] and line.strip()]
    return commands, outside, findings


def _repo_path(value: str, name: str, path: str) -> list[Finding]:
    if not is_repo_relative(value):
        return [_f(f"`## {name}` entry {value!r} is not a repo-relative path", "write a path relative to the repo root, without `..`", path)]
    return []


def context_path(entry: str) -> str:
    return re.split(r"::|#", entry, maxsplit=1)[0]


def context_conflicts(entries: Sequence[str]) -> list[str]:
    whole = {entry for entry in entries if context_path(entry) == entry}
    return sorted(whole & {context_path(entry) for entry in entries if context_path(entry) != entry})


def context_excerpt(entry: str, text: str | None) -> str:
    """Resolve a Context entry against text; validate its extension before text is read."""
    path = context_path(entry)
    selector = entry[len(path) :]
    if not selector:
        return text or ""
    if selector.startswith("::"):
        if Path(path).suffix != ".py":
            raise ValueError("Python selectors require a .py file")
        name = selector[2:]
        if text is None:
            return ""
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            raise ValueError(f"cannot parse Python file: {exc.msg}") from exc
        parts = name.split(".")
        nodes = tree.body
        if len(parts) == 2:
            cls = next((n for n in nodes if isinstance(n, ast.ClassDef) and n.name == parts[0]), None)
            nodes = cls.body if cls else []
        elif len(parts) != 1:
            nodes = []
        matches = [
            n
            for n in nodes
            if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == parts[-1])
            or (len(parts) == 1 and isinstance(n, ast.ClassDef) and n.name == name)
            or (len(parts) == 1 and isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name)
            or (len(parts) == 1 and isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == name)
        ]
        if len(matches) != 1:
            raise ValueError(f"Python selector {name!r} must match exactly one definition")
        node = matches[0]
        start = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        return "".join(text.splitlines(keepends=True)[start - 1 : node.end_lineno])
    if Path(path).suffix != ".md":
        raise ValueError("heading selectors require a .md file")
    if text is None:
        return ""
    heading = selector[1:]
    lines = text.splitlines(keepends=True)
    headings = []
    fence = None
    for i, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end() :].strip():
                fence = None
            continue
        if fence is None and (match := re.match(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*(?:\r?\n)?$", line)):
            headings.append((i, len(match[1]), match[2]))
    matches = [(i, level) for i, level, title in headings if heading and (title == heading or title.startswith(heading + " "))]
    if len(matches) != 1:
        raise ValueError(f"heading {heading!r} must match exactly one heading")
    start, level = matches[0]
    end = next((i for i, depth, _ in headings if i > start and depth <= level), len(lines))
    return "".join(lines[start:end])


def _criteria(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        if m := _ITEM.match(line):
            items.append(m.group(1))
        elif line.strip() and items:
            items[-1] += " " + line.strip()
        elif line.strip():
            items.append(line.strip())
    return items


def render_context(repo: Path, entry: str) -> str:
    """Read and render one ticket Context entry."""
    return context_excerpt(entry, (repo / context_path(entry)).read_text())


def _boundary_findings(body: str, path: str) -> list[Finding]:
    road = "write `none` with a non-empty `- reason:` or boundary entries with the required labeled bullets"
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if lines and lines[0] == "none":
        if len(lines) == 2 and re.fullmatch(r"- reason:\s*\S.*", lines[1]):
            return []
        return [_f("`## Boundary contract` none needs a non-empty reason", road, path)]
    common = {"disposition", "owner", "consumers", "observable change", "compatibility", "acceptance", "tests", "post-merge source of truth"}
    findings = []
    entries: list[list[str]] = []
    for line in lines:
        if re.fullmatch(r"###\s+\S.*", line):
            entries.append([])
        elif entries:
            entries[-1].append(line)
        else:
            return [_f("`## Boundary contract` needs a boundary heading", road, path)]
    if not entries:
        return [_f("`## Boundary contract` is empty", road, path)]
    for entry in entries:
        fields = {}
        for line in entry:
            match = re.fullmatch(r"- ([^:]+):\s*(.*)", line)
            if not match or not match[2].strip() or match[1] in fields:
                findings.append(_f("`## Boundary contract` has an invalid or empty field", road, path))
                continue
            fields[match[1]] = match[2].strip()
        required = common | ({"closest existing", "earning reason"} if fields.get("disposition") == "create" else set())
        for field in sorted(required - fields.keys()):
            findings.append(_f(f"`## Boundary contract` missing {field}", f"add a non-empty `- {field}:` bullet", path))
        if fields.get("disposition") not in {"reuse", "extend", "replace", "create"}:
            findings.append(_f("`## Boundary contract` has an invalid disposition", "set disposition to reuse, extend, replace, or create", path))
    return findings


def _valid_ref(ref: str, *, qualified: bool) -> bool:
    if qualified and ":" in ref:
        project, _, target = ref.partition(":")
        return bool(STEM.fullmatch(project) and STEM.fullmatch(target))
    return bool(STEM.fullmatch(ref))


def _qualify_ref(ref: str, project_slug: str) -> str:
    return ref if ":" in ref else f"{project_slug}:{ref}"


def _parse_ticket(stem: str, text: str, repo: Path, *, evidence: bool, known_stems: Collection[str] | None = None, project_slug: str | None = None) -> Ticket:
    """Validate one ticket against the full ticket grammar; raise TicketInvalid with every finding.

    `repo` resolves `Context` / `On-demand` existence and ordering stems.
    """
    path = ticket_path(stem)
    findings = stem_findings(stem)
    split = split_frontmatter(text)
    if split is None:
        raise TicketInvalid(findings + [_f("ticket.md has no frontmatter", "open the file with a `---` fenced YAML frontmatter block", path)])
    data, errs = _load_frontmatter(split[0], path)
    if data is None:
        raise TicketInvalid(findings + errs)
    fm = None
    try:
        fm = Frontmatter.model_validate(data)
    except ValidationError as e:
        allowed = ", ".join(Frontmatter.model_fields)
        findings += [
            _f(
                f"frontmatter `{'.'.join(map(str, err['loc']))}`: {err['msg']}",
                f"frontmatter carries only {allowed}; fix the value to its closed vocabulary or move non-scheduling detail into the body",
                path,
            )
            for err in e.errors()
        ]

    sections, errs = _sections(split[1], path)
    findings += errs
    if evidence and fm is not None and fm.state not in {"merged", "rejected"} and "Boundary contract" in sections:
        findings += _boundary_findings(sections["Boundary contract"], path)
    kind = fm.kind if fm is not None else data.get("kind")
    render, render_errors = parse_render(sections.get("Render", ""), path) if kind == "graphics" and "Render" in sections else ({}, [])
    findings += render_errors
    for name in REQUIRED_SECTIONS:
        if name == "Goal / Why" and kind == "graphics" and render.get("mode") == ["generate"] and name in sections:
            continue
        if name == "Boundary contract" and (not evidence or fm is None or fm.state in {"merged", "rejected"}):
            continue
        if not sections.get(name):
            findings.append(_f(f"missing or empty body section `## {name}`", f"add a non-empty `## {name}` section", path))

    tickets_root = repo / TICKETS_DIR
    depends: list[str] = []
    if text_ := sections.get("Depends on"):
        items, errs = (["none"], []) if text_.strip() == "none" else _bullets(text_, "Depends on", path)
        findings += errs
        if items != ["none"]:
            for dep in items:
                if dep == stem or (known_stems is not None and project_slug is not None and dep == f"{project_slug}:{stem}"):
                    findings.append(_f(f"`## Depends on` names the ticket itself ({dep!r})", "drop the self-edge", path))
                elif not _valid_ref(dep, qualified=known_stems is not None) or not (dep in known_stems if known_stems is not None else (tickets_root / dep / TICKET_FILE).is_file()):
                    findings.append(_f(f"`## Depends on` stem {dep!r} does not resolve to an existing ticket", f"name an existing `{TICKETS_DIR}/<stem>/` dir, or `none`", path))
                else:
                    depends.append(dep)

    runs_before: list[str] = []
    if "Runs before" in sections:
        items, errs = _bullets(sections["Runs before"], "Runs before", path)
        findings += errs
        if not items:
            findings.append(_f("`## Runs before` has no stems", "list existing ticket stems as bullets, or remove the section", path))
        for target in items:
            if target == stem or (known_stems is not None and project_slug is not None and target == f"{project_slug}:{stem}"):
                findings.append(_f(f"`## Runs before` names the ticket itself ({target!r})", "drop the self-edge", path))
            elif target == "none" or not _valid_ref(target, qualified=known_stems is not None) or not (target in known_stems if known_stems is not None else (tickets_root / target).is_dir()):
                findings.append(_f(f"`## Runs before` stem {target!r} does not resolve to an existing ticket dir", "name an existing `tickets/<stem>/` dir, or remove the section", path))
            else:
                runs_before.append(target)

    context: list[str] = []
    if text_ := sections.get("Context"):
        items, errs = _bullets(text_, "Context", path)
        findings += errs
        for conflict in context_conflicts(items):
            findings.append(_f(f"`## Context` lists {conflict!r} both whole and by section", "list the whole file or its sections, not both", path))
        for item in items:
            source = context_path(item)
            if errs := _repo_path(source, "Context", path):
                findings += errs
            elif Path(source).parent == Path("clutch/specs") and source.endswith(".md"):
                findings.append(_f(f"`## Context` cites the prompt spec {item}; prompt-spec files are never Context", "list the spec under `## On-demand` and fence it", path))
            elif (known_stems is not None and Path(source).is_relative_to(TICKETS_DIR)) or not (repo / source).is_file():
                findings.append(
                    _f(
                        f"`## Context` path {item!r} does not exist as a file",
                        "Context lists EXISTING read-first files; name a file this ticket creates in `## Scope fence` and `## Verification` only",
                        path,
                    )
                )
            else:
                try:
                    context_excerpt(item, None)
                    render_context(repo, item)
                except (ValueError, UnicodeError) as exc:
                    findings.append(
                        _f(
                            f"`## Context` entry {item!r}: {exc}",
                            "select an existing definition or unique heading in a matching file, or list the whole file; "
                            "Context embeds UTF-8 text files only, so name a binary file by path in `## Goal / Why` or `## Scope in / Scope out`",
                            path,
                        )
                    )
                else:
                    context.append(item)

    fence: list[str] = []
    if text_ := sections.get("Scope fence"):
        items, errs = _bullets(text_, "Scope fence", path)
        findings += errs
        for item in items:
            findings += (errs := _repo_path(item, "Scope fence", path))
            if errs:
                continue
            fence.append(item)

    on_demand: list[str] = []
    if text_ := sections.get("On-demand"):
        items, errs = _bullets(text_, "On-demand", path)
        findings += errs
        for item in items:
            if errs := _repo_path(item, "On-demand", path):
                findings += errs
            elif (known_stems is not None and Path(item).is_relative_to(TICKETS_DIR)) or not (repo / item).is_file():
                findings.append(_f(f"`## On-demand` path {item!r} does not exist", "list only EXISTING files the implementer reads from the worktree", path))
            elif not any(item == f or item.startswith(f.rstrip("/") + "/") for f in fence):
                findings.append(_f(f"`## On-demand` path {item!r} is not covered by `## Scope fence`", "fence it, or move a read-only reference to `## Context`", path))
            elif item in {context_path(entry) for entry in context}:
                findings.append(_f(f"`## On-demand` path {item!r} is also in `## Context`", "keep it in exactly one of the two sections", path))
            else:
                on_demand.append(item)

    if text_ := sections.get("Acceptance criteria"):
        if m := BANNED_ADJECTIVES.search(text_):
            findings.append(_f(f"`## Acceptance criteria` uses the unmeasurable adjective {m.group(1)!r}", 'state a measurable outcome ("exits 0 when...", "is unchanged")', path))
        for item in _criteria(text_):
            visual = re.fullmatch(r"visual:\s*([^:]+):\s*(\S.*)", item)
            if "`" not in item and not (kind == "graphics" and visual):
                findings.append(_f(f"acceptance criterion {item!r} names no check", "name the `## Verification` command or the observable artifact that checks it, in backticks", path))

    commands: list[tuple[str, ...]] = []
    if text_ := sections.get("Verification"):
        commands, outside, errs = _fenced_commands(text_, "Verification", path)
        findings += errs
        if outside:
            findings.append(_f("`## Verification` has text outside its fenced block", "keep only the fenced command block in `## Verification`", path))

    regression, carries = (), ()
    if "Render" in sections and kind != "graphics":
        findings.append(_f("`## Render` is present on a non-graphics ticket", "remove `## Render` or choose `kind: graphics`", path))
    elif kind == "graphics" and "Render" not in sections:
        findings.append(_f("a graphics ticket has no `## Render` section", "add `## Render` with mode and artifacts", path))
    if "Regression" in sections:
        if kind != "bug":
            findings.append(_f("`## Regression` is present on a non-bug ticket", "drop `## Regression`, or set `kind: bug` if this ticket fixes a defect", path))
        regression, carries, errs = _regression(sections["Regression"], path)
        findings += errs
    elif kind == "bug":
        findings.append(_f("a `kind: bug` ticket has no `## Regression` section", "add `## Regression`: one fenced reproducing command plus `- carries: <path-prefix>` bullets", path))

    expected = stuck = 0
    if text_ := sections.get("Time budget"):
        items, errs = _bullets(text_, "Time budget", path)
        findings += errs
        budget = {m.group(1): int(m.group(2)) for item in items if (m := _BUDGET.match(item))}
        reasons = [item for item in items if item.startswith("reason:")]
        if len(items) != 2 + len(reasons) or len(reasons) > 1 or set(budget) != {"expected", "stuck"} or 0 in budget.values():
            findings.append(_f("`## Time budget` is not an expected/stuck minutes pair", "write `- expected: <int>m`, `- stuck: <int>m`, and optionally `- reason: <text>`", path))
        else:
            expected, stuck = budget["expected"], budget["stuck"]
            if stuck <= expected:
                findings.append(_f(f"`## Time budget` stuck: {stuck}m must exceed expected: {expected}m", "set stuck greater than expected (the stage deadline is the stuck budget)", path))

    if findings or fm is None:
        raise TicketInvalid(findings)
    ticket = Ticket(
        stem=stem,
        frontmatter=fm,
        sections=sections,
        depends=tuple(depends),
        context=tuple(context),
        on_demand=tuple(on_demand),
        scope_fence=tuple(fence),
        verification=tuple(commands),
        expected_minutes=expected,
        stuck_minutes=stuck,
        runs_before=tuple(runs_before),
        regression=regression,
        carries=carries,
    )
    if evidence and (findings := evidence_findings(ticket, repo, paths=() if known_stems is not None else None)):
        raise TicketInvalid(findings)
    return ticket


def parse_ticket(stem: str, text: str, repo: Path, *, known_stems: Collection[str] | None = None) -> Ticket:
    return _parse_ticket(stem, text, repo, evidence=True, known_stems=known_stems)


def _regression(text: str, path: str) -> tuple[tuple[str, ...], tuple[str, ...], list[Finding]]:
    commands, outside, findings = _fenced_commands(text, "Regression", path)
    if len(commands) > 1:
        findings.append(_f("`## Regression` holds more than one command", "reduce it to the ONE command that reproduces the defect", path))
    carries = [line for line in outside if re.fullmatch(r"- carries: \S+", line.strip())]
    if not carries or len(carries) != len(outside):
        findings.append(
            _f(
                "`## Regression` needs `- carries: <path-prefix>` bullets and nothing else outside the fence",
                "add one `- carries: <path-prefix>` bullet per branch-added test/fixture path the command needs",
                path,
            )
        )
    prefixes = tuple(line.strip().removeprefix("- carries: ") for line in carries)
    for prefix in prefixes:
        findings += _repo_path(prefix, "Regression carries", path)
        if not TEST_FIXTURE_DIRS.intersection(Path(prefix).parts):
            findings.append(_f(f"`## Regression` carries prefix {prefix!r} is not a test/fixture path", "carry a reproducer under `tests/`", path))
    return (commands[0] if len(commands) == 1 else ()), prefixes, findings


def parse_render(text: str, path: str) -> tuple[dict, list[Finding]]:
    """Parse the graphics render declaration without executing it."""
    findings = []
    fields: dict = {}
    lines = text.splitlines()
    fence_lines = [i for i, line in enumerate(lines) if line.strip().startswith("```")]
    outside = lines
    if fence_lines:
        commands, outside, errs = _fenced_commands(text, "Render", path)
        findings += errs
        fields["command"] = commands
    for line in outside:
        if not line.strip():
            continue
        match = re.fullmatch(r"- (mode|artifact|input|reference|candidates|carries|presence):\s*(\S+)", line.strip())
        if not match:
            findings.append(_f("invalid `## Render` entry", "use mode, artifact, input, reference, candidates, carries or presence bullets", path))
            continue
        key, value = match.groups()
        fields.setdefault(key, []).append(value)
        if key in {"artifact", "input", "reference", "carries"}:
            findings += _repo_path(value, "Render", path)
    presence = fields.get("presence", [])
    if len(presence) > 1 or any(value != "embedding" for value in presence):
        findings.append(_f("invalid Render presence", "use at most one `- presence: embedding` bullet", path))
    mode = fields.get("mode", [])
    if len(mode) != 1 or mode[0] not in {"command", "generate"}:
        findings.append(_f("`## Render` needs one valid mode", "set `- mode: command` or `- mode: generate`", path))
    if not fields.get("artifact"):
        findings.append(_f("`## Render` needs an artifact", "add `- artifact: <repo-relative path>`", path))
    candidates = fields.get("candidates", [])
    if len(candidates) > 1 or any(c not in {"1", "2", "3", "4", "5"} for c in candidates):
        findings.append(_f("invalid Render candidates", "set one `- candidates:` value from 1 to 5", path))
    if mode == ["generate"] and (fence_lines or fields.get("carries")):
        findings.append(_f("generate Render cannot carry a command", "remove the command and carries bullets", path))
    if mode == ["command"]:
        if not fence_lines:
            findings.append(_f("command Render needs one fenced command", "add one fenced argv command", path))
        elif len(fields.get("command", [])) != 1:
            findings.append(_f("command Render needs exactly one command", "keep one argv command in the fence", path))
        if not fields.get("carries") or fields.get("input") or candidates:
            findings.append(_f("invalid command Render fields", "add carries and remove input and candidates", path))
        for prefix in fields.get("carries", []):
            if not TEST_FIXTURE_DIRS.intersection(Path(prefix).parts):
                findings.append(_f("Render carries is not a test/fixture path", "carry a render command under `tests/`", path))
    return fields, findings


def depends_cycle(stem: str, edges: Mapping[str, Sequence[str]]) -> list[str] | None:
    """A dependency path from `stem` back to itself, or None."""
    stack: list[tuple[str, list[str]]] = [(d, [stem, d]) for d in edges.get(stem, ())]
    seen: set[str] = set()
    while stack:
        node, trail = stack.pop()
        if node == stem:
            return trail
        if node in seen:
            continue
        seen.add(node)
        stack += [(d, trail + [d]) for d in edges.get(node, ())]
    return None


def _graph(repo: Path, section: str = "Depends on") -> dict[str, list[str]]:
    """Read each on-disk ticket's named section leniently; a malformed ticket contributes no edges."""
    edges: dict[str, list[str]] = {}
    root = repo / TICKETS_DIR
    for ticket in sorted(root.glob(f"*/{TICKET_FILE}")):
        split = split_frontmatter(ticket.read_text())
        if split is None:
            continue
        sections, _ = _sections(split[1], "")
        items, _ = _bullets(sections.get(section, ""), section, "")
        edges[ticket.parent.name] = [i for i in items if i != "none"]
    return edges


def validate_ticket(stem: str, text: str, repo: Path, *, _settled: bool = False, graphs=None, known_stems: Collection[str] | None = None, project_slug: str | None = None) -> Ticket:
    """The full intake lint: grammar and acyclicity."""
    if known_stems is None and not _settled:
        ticket = parse_ticket(stem, text, repo)
    else:
        ticket = _parse_ticket(stem, text, repo, evidence=not _settled, known_stems=known_stems, project_slug=project_slug)
    if known_stems is not None and graphs is None:
        graphs = ({}, {})
    for index, (section, refs) in enumerate((("Depends on", ticket.depends), ("Runs before", ticket.runs_before))):
        edges = dict(graphs[index]) if graphs is not None else _graph(repo, section)
        key = stem
        if known_stems is not None and project_slug is not None:
            key = _qualify_ref(stem, project_slug)
            edges = {_qualify_ref(k, project_slug): [_qualify_ref(r, project_slug) for r in targets] for k, targets in edges.items()}
            refs = tuple(_qualify_ref(r, project_slug) for r in refs)
        edges[key] = list(refs)
        if cycle := depends_cycle(key, edges):
            raise TicketInvalid([_f(f"`## {section}` closes a cycle: {' -> '.join(cycle)}", "drop the edge that inverts the intended order", ticket_path(stem))])
    return ticket


# --- intake -------------------------------------------------------------------------------------


def _regular_evidence(path: Path, directory: Path) -> bool:
    return path.is_file() and not any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(directory))


def lint_memory(
    stem: str,
    text: str,
    repo: Path,
    *,
    known_stems: Collection[str] = (),
    graphs: tuple[Mapping[str, Sequence[str]], Mapping[str, Sequence[str]]] = ({}, {}),
    evidence: bool = False,
    project_slug: str | None = None,
) -> tuple[Ticket | None, list[Finding]]:
    """Lint supplied markdown using only the caller's ticket inventory and ordering graphs."""
    try:
        ticket = validate_ticket(stem, text, repo, _settled=not evidence, known_stems=known_stems, graphs=graphs, project_slug=project_slug)
    except TicketInvalid as exc:
        return None, exc.findings
    return ticket, lint_findings(ticket, repo)


def lint_findings(ticket: Ticket, repo: Path) -> list[Finding]:
    """Decidable authoring rules, separate from scan and merge admission."""
    path = ticket_path(ticket.stem)
    findings = []
    for section, text in (
        ("Acceptance criteria", ticket.sections["Acceptance criteria"]),
        ("Verification", "\n".join(" ".join(command) for command in ticket.verification)),
    ):
        if re.search(r"\bgit[ \t]+diff\b[^\n]*--name-only\b[^\n]*(?<![\w./-])main(?![\w/-]|\.\.\.)", text):
            findings.append(_f(f"`## {section}` compares changed files against main", "compare with the merge base: `git diff --name-only main...HEAD`", path))
    for command in ticket.verification:
        for index in range(len(command) - 2):
            if Path(command[index]).name == "clutch" and command[index + 1] == "meta" and command[index + 2] in {"check", "refresh", "fill"}:
                findings.append(_f(f"`## Verification` runs meta {command[index + 2]}", "Check owns meta headers; drop the meta verb from Verification and criteria", path))
                break
        if Path(command[0]).name in {"rg", "grep", "egrep", "fgrep", "ripgrep"}:
            findings.append(
                _f(
                    f"`## Verification` runs search program {command[0]}",
                    "put the intended positive or negative assertion in a ticket-owned unit test or check command with a pass/fail exit code",
                    path,
                )
            )
    for criterion in _criteria(ticket.sections["Acceptance criteria"]):
        if match := re.search(r"`[^`\n]*\bclutch[ \t]+meta[ \t]+(check|refresh|fill)\b[^`\n]*`", criterion):
            findings.append(_f(f"`## Acceptance criteria` runs meta {match.group(1)}", "Check owns meta headers; drop the meta verb from Verification and criteria", path))
    expected, stuck = ticket.expected_minutes, ticket.stuck_minutes
    if expected > 60:
        findings.append(_f(f"`## Time budget` expected {expected}m exceeds 60m", "split into more tickets, each its own stem; never raise the budget instead", path))
    if stuck != 2 * expected:
        findings.append(_f(f"`## Time budget` stuck {stuck}m is not twice expected {expected}m", "set `stuck` to twice `expected`", path))
    if 30 < expected <= 60:
        items, _ = _bullets(ticket.sections["Time budget"], "Time budget", path)
        if not any(item.startswith("reason:") and item[len("reason:") :].strip() for item in items):
            findings.append(_f(f"`## Time budget` expected {expected}m has no reason", "split when possible, otherwise add `- reason: <why it is not split>`", path))
    if ticket.regression and not any(
        not Path(arg).is_absolute() and ".." not in Path(arg).parts and any(str(Path(arg)) == prefix.rstrip("/") or str(Path(arg)).startswith(prefix.rstrip("/") + "/") for prefix in ticket.carries)
        for arg in ticket.regression
    ):
        findings.append(
            _f(
                "`## Regression` command does not name a carried file",
                "run a reproducer under a `carries:` prefix; a bare test runner such as `pytest -q` does not speak the regression protocol",
                path,
            )
        )
    if ticket.regression and "/" in ticket.regression[0]:
        program = ticket.regression[0]
        if (
            Path(program).is_absolute()
            or ".." in Path(program).parts
            or not any(str(Path(program)) == prefix.rstrip("/") or str(Path(program)).startswith(prefix.rstrip("/") + "/") for prefix in ticket.carries)
        ):
            findings.append(
                _f(f"`## Regression` command runs {program}, which the base worktree does not have", "start the command with a program on PATH, such as `uv run python <carried reproducer>`", path)
            )
    for prefix in ticket.carries:
        if not any(prefix.rstrip("/") == fence.rstrip("/") or prefix.startswith(fence.rstrip("/") + "/") for fence in ticket.scope_fence):
            findings.append(_f(f"`## Regression` carries prefix {prefix!r} is outside `## Scope fence`", "add the carried prefix to `## Scope fence`", path))
    if ticket.frontmatter.kind == "graphics":
        render, _ = parse_render(ticket.sections["Render"], path)
        criteria = _criteria(ticket.sections["Acceptance criteria"])
        visuals = [item for item in criteria if item.startswith("visual:")]
        for item in visuals:
            match = re.fullmatch(r"visual:\s*([^:]+):\s*(\S.*)", item)
            if not match or match.group(1).strip() not in render.get("artifact", []):
                findings.append(_f("visual criterion names an undeclared artifact", "declare the artifact in `## Render` and state an observable", path))
        if not any(not item.startswith("visual:") for item in criteria):
            findings.append(_f("graphics ticket needs a mechanical criterion", "add a non-visual criterion naming a check in backticks", path))
        if render.get("mode") == ["generate"]:
            if not render.get("input") and not ticket.sections.get("Goal / Why", "").strip():
                findings.append(_f("generate Render has no input or prompt", "add an input or a prompt in `## Goal / Why`", path))
            if len(render.get("input", [])) > 3:
                findings.append(_f("generate Render has more than three inputs", "use at most three input images", path))
        if render.get("mode") == ["command"]:
            prefixes = render.get("carries", [])
            command = render.get("command", [[]])[0]
            if not any(is_repo_relative(arg) and in_fence(arg, prefixes) for arg in command):
                findings.append(_f("Render command does not name a carried file", "name a path under a carries prefix", path))
            for prefix in prefixes:
                if not in_fence(prefix, ticket.scope_fence):
                    findings.append(_f(f"Render carries prefix {prefix!r} is outside `## Scope fence`", "add the prefix to the scope fence", path))
    scope = ticket.sections["Scope in / Scope out"]
    if (
        any((f == "clutch/specs" or f.startswith("clutch/specs/")) and f.endswith(".md") for f in ticket.scope_fence)
        and re.search(r"\bversion\b", scope, re.IGNORECASE)
        and not any(f.rstrip("/") == "tests" or f.startswith("tests/") for f in ticket.scope_fence)
    ):
        findings.append(_f("a bumped prompt spec needs a fenced test pin", "fence the test that pins the spec file", path))
    documents = set(re.findall(r"[\w./-]+\.md\b", scope.split("Out:", 1)[0]))
    unfenced = sorted(
        doc
        for doc in documents
        if not Path(doc).is_absolute()
        and ".." not in Path(doc).parts
        and not (doc == "tickets" or doc.startswith("tickets/"))
        and (repo / doc).is_file()
        and not any(doc == f.rstrip("/") or doc.startswith(f.rstrip("/") + "/") for f in ticket.scope_fence)
    )
    if unfenced:
        findings.append(_f(f"documents named in Scope in are not fenced: {', '.join(unfenced)}", "fence the document and say which part to update, or drop the mention", path))
    gate_path = repo / "test-gate.toml"
    if gate_path.exists():
        try:
            gate = parse_gate(gate_path.read_text())
        except GateInvalid as exc:
            findings.append(_f(f"invalid test-gate.toml: {exc}", "repair test-gate.toml to match the coverage gate schema", "test-gate.toml"))
        else:
            if not any(prefix.startswith("tests/unit/") for prefix in ticket.scope_fence):
                for file, floor in gate.files.items():
                    if floor > 0 and any(file == prefix.rstrip("/") or file.startswith(prefix.rstrip("/") + "/") for prefix in ticket.scope_fence):
                        findings.append(_f(f"fenced file {file!r} has unit coverage floor {floor}", "fence a test file under `tests/unit/` that runs the changed lines", path))
    return findings


def evidence_findings(ticket: Ticket, repo: Path, *, paths: Collection[str] | None = None) -> list[Finding]:
    """Check durable bug evidence; intake supplies only paths it can commit."""
    if ticket.frontmatter.kind != "bug" or ticket.frontmatter.state in {"merged", "rejected"}:
        return []
    return missing_evidence_findings(ticket.stem, repo, paths=paths)


def missing_evidence_findings(stem: str, repo: Path, *, paths: Collection[str] | None = None) -> list[Finding]:
    """Check evidence even while a newly authored bug still has grammar placeholders."""
    directory = repo / TICKETS_DIR / stem / "evidence"
    candidates = directory.rglob("*") if paths is None else (repo / p for p in paths)
    if any(p.is_relative_to(directory) and _regular_evidence(p, directory) for p in candidates):
        return []
    rel = directory.relative_to(repo).as_posix()
    return [
        _f(
            "a `kind: bug` ticket has no evidence file",
            f"add the observed failure (output, log excerpt, or captured command output) as a file under {rel}; the evidence file must not be gitignored",
            rel,
        )
    ]


@dataclass(frozen=True)
class IntakeResult:
    committed: tuple[str, ...]
    refused: Mapping[str, list[Finding]]


def _porcelain(out: str) -> list[tuple[str, str]]:
    entries = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        status, path = line[:2], line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entries.append((status, path.strip('"')))
    return entries


def _pending(repo: Path, entries: list[tuple[str, str]]) -> dict[str, bool]:
    """Pending ticket stem -> True when the stem is NEW (no committed predecessor)."""
    pending: dict[str, bool] = {}
    for status, path in entries:
        if status[1] == "D" or status[0] == "D":
            continue
        new = status == "??" or status[0] == "A"
        if path.endswith("/") and status == "??":
            # An untracked dir collapses its contents into one porcelain line.
            for ticket in (repo / path).glob(f"**/{TICKET_FILE}"):
                rel = ticket.relative_to(repo).as_posix()
                if _is_ticket_path(rel):
                    pending[rel.split("/")[1]] = True
        elif _is_ticket_path(path):
            pending[path.split("/")[1]] = new
    return pending


def _is_ticket_path(path: str) -> bool:
    parts = path.split("/")
    return len(parts) == 3 and parts[0] == TICKETS_DIR and parts[2] == TICKET_FILE


def stamp(text: str, key: str, value: str) -> str:
    """Set one frontmatter key in place, leaving every other line byte-identical."""
    raw, body = split_frontmatter(text)  # type: ignore[misc]
    lines = raw.splitlines()
    line = f"{key}: {value}"
    hits = [i for i, existing in enumerate(lines) if re.match(rf"{key}\s*:", existing)]
    if hits:
        lines[hits[0]] = line
    else:
        lines.append(line)
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def _intake_claims(stem: str, text: str, new: bool) -> tuple[str, list[Finding]]:
    """Stamp new human sources and confirm only when no state was authored; return the text to commit."""
    path = ticket_path(stem)
    split = split_frontmatter(text)
    if split is None:
        return text, []  # the grammar lint reports it
    data, errs = _load_frontmatter(split[0], path)
    if data is None:
        return text, errs
    if not new:
        # An established stem keeps the source it was committed with; intake never restamps it.
        return text, []
    source = data.get("source", "human")
    if source != "human":
        return text, [
            _f(
                f"new stem claims `source: {source}`; only the machine writes `seed` or `box:<class>`",
                "drop the `source:` line (intake stamps `source: human`) -- machine-originated work enters through the Suggestion Box",
                path,
            )
        ]
    state = data.get("state", "draft")
    if state not in ("draft", "confirmed"):
        return text, [_f(f"new stem is authored `state: {state}`", "author new work as `state: draft` or `confirmed`; confirm drafts after review", path)]
    text = stamp(text, "source", "human")
    return (stamp(text, "state", "confirmed") if "state" not in data else text), []


def _intake_stray(repo: Path, entries: list[tuple[str, str]], evidence: Mapping[str, list[str]]) -> list[str]:
    pending = _pending(repo, entries)
    allowed = {ticket_path(s) for s in pending} | {p for paths in evidence.values() for p in paths}
    return sorted(p for st, p in entries if st[0] not in " ?" and (p not in allowed or "D" in st))


def _intake_plan_stem(repo: Path, stem: str, new: bool, paths: Collection[str], state: str | None, *, graphs=None) -> tuple[str, str, Ticket | list[Finding]]:
    """Read and validate one pending stem without writing or invoking git."""
    text = (repo / ticket_path(stem)).read_text()
    stamped, findings = _intake_claims(stem, text, new)
    try:
        if findings:
            raise TicketInvalid(findings)
        settled = state in {"merged", "already_satisfied", "rejected"}
        kwargs = {"graphs": graphs} if graphs is not None else {}
        ticket = validate_ticket(stem, stamped, repo, _settled=True, **kwargs) if settled else validate_ticket(stem, stamped, repo, **kwargs)
        if not settled and (findings := lint_findings(ticket, repo) + evidence_findings(ticket, repo, paths=paths)):
            raise TicketInvalid(findings)
    except TicketInvalid as exc:
        return text, stamped, exc.findings
    return text, stamped, ticket


async def intake_pending(repo, git, entries):
    """Read the committable evidence and stray paths for one porcelain listing."""
    pending = _pending(repo, entries)
    paths = (await git._run(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", f"{TICKETS_DIR}/")).split("\0")
    evidence = {}
    for stem in pending:
        directory = repo / TICKETS_DIR / stem / "evidence"
        prefix = f"{TICKETS_DIR}/{stem}/evidence/"
        evidence[stem] = sorted({p for p in paths if p.startswith(prefix) and _regular_evidence(repo / p, directory)})
    return pending, evidence, _intake_stray(repo, entries, evidence)


async def run_ticket_lint_checks(repo, rel_path, checks, *, exec_, env):
    findings = []
    for entry in checks:
        try:
            rc, out, err = await exec_.run([*entry.argv, rel_path], cwd=repo, env=env, timeout=30.0)
            if rc == 0:
                continue
            detail = " ".join((err or out).split())[:500] or f"exit code {rc}"
        except (ExecutableNotFound, OSError, TimeoutError) as exc:
            detail = f"{type(exc).__name__}: {exc}".strip()
        findings.append(Finding(code=entry.code, path=rel_path, message=f"Ticket hygiene check failed: {detail}", paved_road="fix the ticket or the configured hygiene command and retry"))
    return findings


def ticket_lint_kwargs(checkout):
    config = getattr(checkout, "config", None)
    checks = getattr(getattr(config, "review", None), "ticket_lint", ())
    if not checks:
        return {}
    from clutch.providers import child_env

    return {"ticket_lint": checks, "exec_": checkout.exec_, "env": child_env(checkout.env, config)}


async def intake(repo: Path, git: Git, journal: Journal, fs: FileSystem, *, stems: Collection[str] | None, ticket_lint=(), exec_=None, env=None, hygiene_fn=None) -> IntakeResult:
    """Validate pending hand-authored ticket files and ticket-plane-commit each clean one.

    Intake holds main_write throughout, with separate commit-lock sections for the
    inventory and each stem, yielding to polling writers between sections.
    A refused ticket stays on disk, uncommitted, untouched.
    """
    async with git.main_write():
        async with git._commit_lock:
            entries = _porcelain(await git.status_porcelain(repo))
            pending, evidence, stray = await intake_pending(repo, git, entries)
            if stray:
                from clutch.status import intake_stray_admission

                admission = intake_stray_admission(stray)
                raise IntakeRefused(_f(admission.message, admission.paved_road))
        from clutch.status import last_states

        states = last_states(journal.read())
        committed: list[str] = []
        refused: dict[str, list[Finding]] = {}
        selected = [stem for stem in sorted(pending) if stems is None or stem in stems]
        if selected:
            await git._commit_lock._sleep(0.1)
        for index, stem in enumerate(selected):
            async with git._commit_lock:
                rel = ticket_path(stem)
                text, stamped, decision = _intake_plan_stem(repo, stem, pending[stem], evidence[stem], states.get(stem))
                if not isinstance(decision, list) and states.get(stem) not in {"merged", "already_satisfied", "rejected"} and ticket_lint:
                    findings = await (hygiene_fn or run_ticket_lint_checks)(repo, rel, ticket_lint, exec_=exec_, env=env)
                    if findings:
                        decision = findings
                if isinstance(decision, list):
                    refused[stem] = decision
                else:
                    fm = decision.frontmatter
                    if stamped != text:
                        fs.write(repo / rel, stamped.encode())
                    paths = [rel, *evidence[stem]]
                    # Pathspec-limited: a refused ticket must never ride along in another stem's commit.
                    try:
                        sha = await git._commit(repo, f"clutch({stem}): ticket", only=paths)
                    except NothingToCommit:
                        pass
                    else:
                        journal.append(EventType.SIGNAL, {"signal": INTAKE_SIGNAL, "source": fm.source, "state": fm.state, "new": pending[stem], "commit": sha}, ticket=stem)
                        committed.append(stem)
            if index + 1 < len(selected):
                await git._commit_lock._sleep(0.1)
        return IntakeResult(committed=tuple(committed), refused=refused)


# --- new ----------------------------------------------------------------------------------------


def order(text: str, *, priority: str | None, runs_before: Sequence[str] | None) -> str:
    """Edit ordering fields without rewriting the rest of the ticket."""
    if priority is not None:
        end = text.index("\n---\n", 4)
        front = text[:end]
        front = re.sub(r"(?m)^(priority\s*:\s*).*$", lambda m: m[1] + priority, front, count=1)
        text = front + text[end:]
    if runs_before is not None:
        headings = []
        offset = 0
        fenced = False
        for line in text.splitlines(keepends=True):
            if line.lstrip().startswith("```"):
                fenced = not fenced
            elif not fenced and (match := _HEADING.match(line.rstrip("\n"))):
                headings.append((match.group(1), offset))
            offset += len(line)
        existing = next((i for i, (name, _) in enumerate(headings) if name == "Runs before"), None)
        if existing is not None:
            start = headings[existing][1]
            end = headings[existing + 1][1] if existing + 1 < len(headings) else len(text)
            section = text[start:end]
            trailing = re.search(r"\n*$", section).group()
            replacement = "## Runs before\n" + "\n".join(f"- {s}" for s in runs_before) + trailing if runs_before else ""
            text = text[:start] + replacement + text[end:]
        elif runs_before:
            i = next(i for i, (name, _) in enumerate(headings) if name == "Depends on")
            end = headings[i + 1][1] if i + 1 < len(headings) else len(text)
            text = text[:end] + "## Runs before\n" + "".join(f"- {s}\n" for s in runs_before) + "\n" + text[end:]
    return text


def template(kind: Kind) -> str:
    """Authoring placeholders beside the grammar, with a regression proof only for bugs."""
    if kind not in KINDS:
        raise ValueError("kind must be feature, bug, chore, or graphics")
    sections = {
        "Depends on": "<none or bullets of existing ticket stems>",
        "Context": "- <existing repo-relative read-first path>",
        "Goal / Why": "<observable outcome and why it matters>",
        "Boundary contract": "<declare boundaries or none with a reason>",
        "Scope in / Scope out": "<what changes and what stays outside this ticket>",
        "Scope fence": "- <repo-relative writable path prefix>",
        "Acceptance criteria": "1. <measurable outcome naming a check in backticks>",
        "Verification": "```\n<argv command that exits 0>\n```",
        "Definition of rejected": "<outcome that rejects the branch>",
        "Time budget": "- expected: <estimated integer minutes>m\n- stuck: <larger deadline in integer minutes>m",
    }
    if kind == "bug":
        sections["Regression"] = "```\n<one argv command emitting the regression_result JSON protocol>\n```\n- carries: <test or fixture path prefix needed by the command>"
    if kind == "graphics":
        sections["Render"] = "- mode: generate\n- artifact: <repo-relative output path>\n- input: <repo-relative input path>\n- candidates: 3"
    body = "".join(f"\n## {name}\n{content}\n" for name, content in sections.items())
    return f"---\nstate: draft\nsource: human\npriority: P2\nkind: {kind}\n---\n" + body


def new_ticket(
    repo,
    stem,
    kind="feature",
    *,
    evidence=(),
    reference=(),
    inputs=(),
    fs=None,
    template_fn=template,
    validate_fn=validate_ticket,
    lint_fn=lint_findings,
    evidence_fn=evidence_findings,
    missing_evidence_fn=missing_evidence_findings,
):
    """Author a ticket and its evidence outside the lock fence."""
    import clutch
    from clutch import runner
    from clutch.seams import LocalFileSystem

    if kind not in get_args(Kind):
        raise runner.Refusal("unknown ticket kind", "choose feature, bug, chore, or graphics", code="invalid_kind")
    if kind == "bug" and not evidence:
        raise runner.Refusal(
            "a bug ticket needs its evidence first", f"save the observed failure (output, log excerpt, or captured command output) to a file, then rerun ticket new {stem} --kind bug --evidence <file>"
        )
    if kind != "bug" and evidence:
        raise runner.Refusal("evidence is for bug tickets", "omit --evidence or choose --kind bug")
    if kind != "graphics" and (reference or inputs):
        raise runner.Refusal("reference and input files are for graphics tickets", "omit --reference and --input or choose --kind graphics")
    sources = [repo / path for path in (*evidence, *reference, *inputs)]
    for source in sources:
        if source.is_symlink() or not source.is_file():
            raise runner.Refusal(f"invalid evidence file: {source}", "supply an existing regular file that is not a symlink")
    if len({source.name for source in sources}) != len(sources):
        raise runner.Refusal("evidence files have duplicate names", "supply files with distinct names")
    if findings := stem_findings(stem):
        raise runner.Refusal(findings[0].message, findings[0].paved_road)
    rel = ticket_path(stem)
    guide = Path(clutch.__file__).parent / "docs" / "host-authoring.md"
    if (repo / rel).exists():
        raise runner.Refusal(f"{rel} already exists", f"read {guide}, then edit it in place, or pick a new stem")
    text = template_fn(kind)
    fs = fs if fs is not None else LocalFileSystem()
    fs.write(repo / rel, text.encode())
    for source in sources:
        directory = "evidence" if kind == "bug" else "reference"
        fs.write(repo / "tickets" / stem / directory / source.name, source.read_bytes())
    findings = []
    try:
        ticket = validate_fn(stem, text, repo)
        findings = lint_fn(ticket, repo) + evidence_fn(ticket, repo)
    except TicketInvalid as e:
        findings = e.findings
        if kind == "bug":
            findings += missing_evidence_fn(stem, repo)
    return rel, guide, findings


def order_ticket(
    checkout,
    stem,
    *,
    priority=None,
    runs_before=None,
    empty_road="supply priority or runs_before",
    stem_findings_fn=stem_findings,
    admission_facts_fn=None,
    lock_holder_fn=None,
    order_admission_fn=None,
    order_fn=order,
    validate_fn=validate_ticket,
):
    from clutch import observe, runner, status

    admission_facts_fn = admission_facts_fn or status.admission_facts
    order_admission_fn = order_admission_fn or status.order_admission
    lock_holder_fn = lock_holder_fn or observe.lock_holder
    if findings := stem_findings_fn(stem):
        raise runner.Refusal(findings[0].message, findings[0].paved_road)
    if priority is None and runs_before is None:
        raise runner.Refusal("no ordering option supplied", empty_road)
    path = checkout.repo / ticket_path(stem)
    exists = path.is_file()
    events = checkout.journal.read() if exists else ()
    facts = admission_facts_fn(events)
    state = facts.states.get(stem)
    holder = lock_holder_fn(checkout.config.state_dir) if state == "running" and stem in facts.orphans else None
    admission = order_admission_fn(stem, facts, exists, holder)
    if admission.outcome == "refuse":
        raise runner.Refusal(admission.message, admission.paved_road)
    text = path.read_bytes().decode()
    try:
        try:
            changed = order_fn(text, priority=priority, runs_before=runs_before)
        except ValueError, StopIteration:
            validate_fn(stem, text, checkout.repo)
            raise runner.Refusal("ticket ordering fields cannot be edited", "use ordinary priority and section headings, then retry ticket order") from None
        ticket = validate_fn(stem, changed, checkout.repo)
        if priority is not None and ticket.frontmatter.priority != priority:
            raise runner.Refusal("priority line cannot be edited", "write priority as a plain `priority: P2` line, then retry ticket order")
    except TicketInvalid as exc:
        admission = order_admission_fn(stem, facts, exists, holder, exc.findings)
        raise runner.Refusal(admission.message, admission.paved_road) from None
    checkout.fs.write(path, changed.encode())
    # CLI validation seams may return only the fields the CLI consumes.
    return {"stem": stem, "path": ticket_path(stem), "priority": ticket.frontmatter.priority, "runs_before": list(getattr(ticket, "runs_before", ()))}


def stuck_ceiling_finding(stuck_minutes: int, ceiling: int) -> str | None:
    if stuck_minutes > ceiling:
        return f"`## Time budget` stuck {stuck_minutes}m exceeds drain.max_ticket_minutes ({ceiling}m); lower `- stuck:` to at most {ceiling}m or split the ticket"
    return None


async def lint_tickets(
    checkout,
    stems=(),
    *,
    admission_facts_fn=None,
    lint_admission_fn=None,
    pending_fn=_pending,
    porcelain_fn=_porcelain,
    intake_claims_fn=_intake_claims,
    validate_fn=validate_ticket,
    lint_fn=lint_findings,
    evidence_fn=evidence_findings,
    judge_fn=None,
    stuck_ceiling_fn=None,
    hygiene_fn=None,
):
    from clutch import status
    from clutch.git import GitError

    admission_facts_fn = admission_facts_fn or status.admission_facts
    lint_admission_fn = lint_admission_fn or status.lint_admission
    rows, refusals = [], []
    from clutch.providers import judge_independence_finding

    judge_fn = judge_fn or judge_independence_finding
    stuck_ceiling_fn = stuck_ceiling_fn or stuck_ceiling_finding
    root = checkout.repo / "tickets"
    valid = total = 0
    exit_code = 0
    try:
        entries = list(root.iterdir())  # Unlike glob, unreadable directories must refuse.
        selected = list(dict.fromkeys(stems)) if stems else sorted(p.name for p in entries if (p / "ticket.md").is_file())
        common_dir = await checkout.git.git_common_dir(checkout.repo)
        repo = checkout.repo.resolve()
        state_dir = checkout.config.state_dir.resolve()
        journal = checkout.journal
        if common_dir.parent != repo and state_dir.is_relative_to(repo):
            journal = Journal(common_dir.parent / state_dir.relative_to(repo), checkout.clock)
        events = journal.read()
        facts = admission_facts_fn(events)
        pending = pending_fn(checkout.repo, porcelain_fn(await checkout.git.status_porcelain(checkout.repo)))
        for stem in selected:
            rel = ticket_path(stem)
            path = checkout.repo / rel
            # Check existence before the stem grammar, without following an escaped path.
            inside = Path(stem).name == stem and stem not in {".", ".."} and path.resolve().is_relative_to(root.resolve())
            admission = lint_admission_fn(stem, facts, inside and path.is_file())
            if admission.outcome == "refuse":
                print(f"{rel}: {admission.message} ({admission.paved_road})")
                refusals.append({"path": rel, "message": admission.message, "paved_road": admission.paved_road})
                total += 1
                exit_code = 2
                continue
            if admission.outcome == "noop":
                continue
            total += 1
            text, findings = intake_claims_fn(stem, path.read_text(), pending.get(stem, False))
            ceiling_finding = None
            judge_finding = None
            try:
                if findings:
                    raise TicketInvalid(findings)
                ticket = validate_fn(stem, text, checkout.repo)
                judge_finding = judge_fn(checkout.config) if ticket.frontmatter.kind == "graphics" else None
                ceiling_finding = stuck_ceiling_fn(ticket.stuck_minutes, checkout.config.drain.max_ticket_minutes)
                paths = await checkout.git._run(checkout.repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", f"tickets/{stem}/evidence/")
                findings = lint_fn(ticket, checkout.repo) + evidence_fn(ticket, checkout.repo, paths=paths.split("\0"))
                kwargs = ticket_lint_kwargs(checkout)
                if not findings and kwargs:
                    checks = kwargs.pop("ticket_lint")
                    findings += await (hygiene_fn or run_ticket_lint_checks)(checkout.repo, rel, checks, **kwargs)
            except TicketInvalid as exc:
                findings = exc.findings
            for finding in findings:
                message = " ".join(finding.message.splitlines())
                road = " ".join(finding.paved_road.splitlines())
                print(f"{finding.path or rel}: {message} ({road})")
                rows.append({"path": finding.path or rel, "code": finding.code, "message": message, "paved_road": road})
            if ceiling_finding:
                print(f"{rel}: {ceiling_finding}")
                rows.append({"path": rel, "code": "stuck_ceiling", "message": ceiling_finding, "paved_road": "lower the stuck budget or split the ticket"})
            if judge_finding:
                print(f"{rel}: {judge_finding}")
                rows.append({"path": rel, "code": "judge_independence", "message": judge_finding, "paved_road": "configure an independent graphics judge"})
            if findings or ceiling_finding or judge_finding:
                exit_code = max(exit_code, 1)
            else:
                valid += 1
    except (OSError, UnicodeError, GitError) as exc:
        print(f"{root}: {exc} (restore ticket and repository readability, then retry clutch ticket lint)")
        refusals.append({"path": str(root), "message": str(exc), "paved_road": "restore ticket and repository readability, then retry clutch ticket lint"})
        exit_code = 2
    print(f"lint: {valid}/{total} tickets valid")
    return {"valid": valid, "total": total, "exit_code": exit_code, "findings": rows, "refusals": refusals}
