"""Workspace registry and one-way Markdown queue views."""

import hashlib
import os
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from clutch.providers import ReviewVendorFact, classify_review_vendor, prefer_cross_vendor

IMPROMPTU_COLUMNS = ("#", "Project", "Stem", "Kind", "P", "Depends on", "Runs before", "Content")
ROADMAP_COLUMNS = ("#", "Project", "Stem", "Owner", "Kind", "P", "Depends on", "Runs before", "Content")
Queue = Literal["impromptu", "roadmap"]


class WorkspaceError(Exception):
    pass


class CheckProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    test_argv: list[str] = []
    gate_argv: list[str] = []
    env: dict[str, str] = {}


class ProjectEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str
    root_path: str
    default_branch: str = "main"
    active: bool = True
    check_profile: CheckProfile = Field(default_factory=CheckProfile)


class DocumentsReviewConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    panel: int = Field(default=3, strict=True, ge=2)
    diverse: bool = False


class DocumentsRenderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pdf: list[str] | None = Field(default=None, strict=True)

    @field_validator("pdf")
    @classmethod
    def _argv(cls, value):
        if value is not None and (not value or not value[0].strip() or any("\0" in arg for arg in value)):
            raise ValueError("provide an argv list with a nonblank executable and no NUL bytes")
        return value


class DocumentsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facets_dir: str | None = None
    review: DocumentsReviewConfig = Field(default_factory=DocumentsReviewConfig)
    render: DocumentsRenderConfig = Field(default_factory=DocumentsRenderConfig)

    @field_validator("facets_dir")
    @classmethod
    def _directory(cls, value):
        if value is not None and (not value.strip() or "\0" in value):
            raise ValueError("provide a nonblank directory without NUL bytes")
        return value


class WorkspaceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    projects: list[ProjectEntry] = []
    documents: DocumentsConfig = Field(default_factory=DocumentsConfig)
    max_runs: int = 2
    author_ahead: int = 3
    provider_routes: dict[str, str | list[str]] = {}

    @field_validator("provider_routes")
    @classmethod
    def _validate_routes(cls, routes):
        for surface, route in routes.items():
            names = (route,) if isinstance(route, str) else route
            if not surface.strip() or not names or any(not name.strip() for name in names):
                raise ValueError("provide a nonblank surface and at least one nonblank provider per route")
        return routes


@dataclass(frozen=True)
class ReviewRouteSelection:
    provider: str | None
    ordered: tuple[str, ...]
    vendor: ReviewVendorFact | None


def select_review_provider(config: WorkspaceConfig, *, implement_provider: str | None = None, unavailable: Collection[str] = ()) -> ReviewRouteSelection:
    route = config.provider_routes.get("review", ())
    candidates = (route,) if isinstance(route, str) else tuple(route)
    ordered = prefer_cross_vendor(candidates, implement_provider, provider_of=str)
    selected = next((name for name in ordered if name not in unavailable), None)
    vendor = None
    if selected is not None and implement_provider is not None:
        vendor = classify_review_vendor(candidates, selected, implement_provider, provider_of=str)
    return ReviewRouteSelection(selected, ordered, vendor)


def default_workspace_dir(env=None) -> Path | None:
    value = (os.environ if env is None else env).get("CLUTCH_WORKSPACE")
    return Path(value) if value else None


def detect_check_profile(root_path: Path) -> dict:
    for markers, argv in [
        (("pyproject.toml",), ["uv", "run", "pytest"]),
        (("package.json", "pnpm-lock.yaml"), ["pnpm", "test"]),
        (("package.json",), ["npm", "test"]),
        (("Cargo.toml",), ["cargo", "test"]),
        (("go.mod",), ["go", "test", "./..."]),
    ]:
        if all((root_path / marker).is_file() for marker in markers):
            return CheckProfile(test_argv=argv).model_dump()
    return {}


def load_workspace(workspace_dir: Path) -> WorkspaceConfig:
    path = workspace_dir / "workspace.yaml"
    try:
        return WorkspaceConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise WorkspaceError(f"{path}: {exc}") from exc


def upsert_workspace_project(workspace_dir: Path, entry: ProjectEntry) -> WorkspaceConfig:
    path = workspace_dir / "workspace.yaml"
    config = load_workspace(workspace_dir) if path.exists() else WorkspaceConfig()
    root = Path(entry.root_path).resolve()
    for i, old in enumerate(config.projects):
        if old.slug == entry.slug or Path(old.root_path).resolve() == root:
            config.projects[i] = entry
            break
    else:
        config.projects.append(entry)
    atomic_write(path, yaml.safe_dump(config.model_dump(), sort_keys=False))
    return config


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(text.encode())
        temp.flush()
        os.fsync(temp.fileno())
        temp.close()
        os.replace(temp.name, path)


def compute_digest(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def check_digest(path: Path, queue: Queue) -> dict:
    info = dict(queue=queue, path=str(path))
    if not path.exists():
        return dict(**info, status="missing", needs_import=False)
    header, _, body = path.read_bytes().partition(b"\n")
    digest = hashlib.sha256(body).hexdigest()
    if header != f"<!-- clutch:view queue={queue} sha256={digest} -->".encode():
        return dict(**info, status="needs_import", needs_import=True)
    return dict(**info, status="clean", needs_import=False, digest=digest)


def write_view(workspace_dir: Path, queue: Queue, rows: list[dict], *, force: bool = False) -> dict:
    render = {"impromptu": render_impromptu, "roadmap": render_roadmap}[queue]
    path = workspace_dir / f"{queue}.md"
    if not force and (status := check_digest(path, queue))["needs_import"]:
        return status
    text = render(rows)
    atomic_write(path, text)
    return dict(queue=queue, path=str(path), status="rendered", needs_import=False, digest=compute_digest(text.partition("\n")[2]))


def render_impromptu(rows: list[dict]) -> str:
    return _render("impromptu", IMPROMPTU_COLUMNS, {"": rows})


def render_roadmap(rows: list[dict]) -> str:
    groups = {}
    for row in rows:
        groups.setdefault(row["milestone"], []).append(row)
    return _render("roadmap", ROADMAP_COLUMNS, groups or {"": []})


def _render(queue, columns, groups):
    lines = [f"# {queue.title()}", ""]
    for milestone, rows in groups.items():
        if milestone:
            lines.extend([f"### {milestone}", ""])
        lines.extend(["| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"])
        for row in rows:
            stem, content = row["stem"], row["content"]
            if row.get("state") == "merged":
                stem = f"~~{stem}~~"
                content = f"merged {(row.get('merged_sha') or '')[:7]} {content}"
            cells = [str(row["row_id"]), row["project_slug"], stem]
            if queue == "roadmap":
                cells.append(row["owner"])
            cells.extend([row["kind"], row["priority"], ", ".join(row["depends_on"]), ", ".join(row["runs_before"]), content])
            lines.append("| " + " | ".join(cell.replace("&", "&amp;").replace("|", "&#124;").replace("\n", "&#10;").replace("\r", "&#13;") for cell in cells) + " |")
        lines.append("")
    body = "\n".join(lines)
    return f"<!-- clutch:view queue={queue} sha256={compute_digest(body)} -->\n{body}"


def parse_impromptu(text: str) -> list[dict]:
    return _parse(text, IMPROMPTU_COLUMNS)


def parse_roadmap(text: str) -> list[dict]:
    return _parse(text, ROADMAP_COLUMNS)


def _parse(text, columns):
    rows = []
    numbers, keys = set(), set()
    milestone = None
    header = separator = False
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("<!-- clutch:view ", "# ")):
            continue
        if line.startswith("### ") and columns == ROADMAP_COLUMNS:
            if (milestone or header) and not separator:
                raise WorkspaceError("Missing roadmap table")
            milestone = line[4:].strip()
            header = separator = False
            continue
        cells = [c.strip().replace("&#124;", "|").replace("&#10;", "\n").replace("&#13;", "\r").replace("&amp;", "&") for c in line[1:-1].split("|")]
        if not line.startswith("|") or not line.endswith("|") or len(cells) != len(columns):
            raise WorkspaceError(f"Malformed table line: {line}")
        if not header:
            if tuple(cells) != columns:
                raise WorkspaceError("Invalid table header")
            header = True
            continue
        if not separator:
            if not all(re.fullmatch(":?-+:?", c) for c in cells):
                raise WorkspaceError("Invalid table separator")
            separator = True
            continue
        number, project, stem, *owner, kind, priority, depends, before, content = cells
        if not number.isdecimal() or int(number) < 1 or (owner and not milestone):
            raise WorkspaceError("Invalid row number or missing milestone")
        merged = stem.startswith("~~") and stem.endswith("~~")
        sha = None
        if merged:
            stem = stem[2:-2]
            short, _, content = content.partition(" ")[2].partition(" ")
            sha = short or None
        key = (project, stem)
        if int(number) in numbers or key in keys:
            raise WorkspaceError(f"Duplicate row: {line}")
        numbers.add(int(number))
        keys.add(key)
        row = dict(row_id=int(number), project_slug=project, stem=stem, kind=kind, priority=priority, content=content, state="merged" if merged else "confirmed", merged_sha=sha)
        if owner:
            row.update(owner=owner[0], milestone=milestone)
        for field, value in (("depends_on", depends), ("runs_before", before)):
            row[field] = [token.strip().strip("`") for token in value.split(",")] if value else []
        rows.append(row)
    if not separator:
        raise WorkspaceError("Missing table header or separator")
    return rows
