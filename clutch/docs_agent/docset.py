"""Document provenance, review scope and read-only drift checks."""

import hashlib
import re
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal, Self

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from clutch.docs_agent.facets import DIMENSIONS, FACET_TAGS
from clutch.workspace import atomic_write, load_workspace

DOCSET_SCHEMA = "clutch.docset/1.0"
DERIVED_STATES = ("current", "stale", "diverged", "stale+diverged", "missing")
ARTIFACT_KINDS = ("built_html", "screenshot", "mechanical_facts")
ARTIFACT_STATES = ("current", "drifted", "missing")


class DocsetError(ValueError):
    pass


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slugify_heading(heading: str) -> str:
    clean = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return re.sub(r"[\s-]+", "-", clean).strip("-") or "section"


def hash_markdown_sections(text: str) -> dict[str, str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True)
    sections = {}
    fence = ""
    slug = ""
    start = 0
    for index, line in enumerate(lines):
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif opening := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = opening[1]
        elif heading := re.fullmatch(r"#{1,6}\s+(.+?)\s*#*", line.rstrip("\n")):
            if slug:
                sections[slug] = hash_bytes("".join(lines[start:index]).encode())
            start = index
            base = slug = slugify_heading(heading[1])
            number = 2
            while slug in sections:
                slug = f"{base}-{number}"
                number += 1
    if slug:
        sections[slug] = hash_bytes("".join(lines[start:]).encode())
    return sections


def _safe(path: str) -> str:
    if not path or PureWindowsPath(path).anchor or ".." in Path(path).parts or "\\" in path or "\0" in path:
        raise ValueError("provide a safe relative path")
    return path


def _facets(values: dict[str, str]) -> dict[str, str]:
    for dim, tag in values.items():
        if dim not in DIMENSIONS or (FACET_TAGS[dim] and tag not in FACET_TAGS[dim]):
            raise ValueError(f"unknown {dim}/{tag}, choose a facet from clutch doc facets")
    return values


def _unique(paths: list[str]) -> list[str]:
    if len(paths) != len(set(paths)):
        raise ValueError("use unique paths")
    return paths


SafePath = Annotated[str, AfterValidator(_safe)]
UniquePaths = Annotated[list[SafePath], AfterValidator(_unique)]
Facets = Annotated[dict[str, str], AfterValidator(_facets)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Nonempty = Annotated[str, Field(min_length=1)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")


class CanonicalDoc(_Record):
    path: SafePath
    facets: Facets
    sections: dict[str, Digest] = {}


class DerivedRender(_Record):
    format: str
    theme: str | None = None
    path: SafePath

    @model_validator(mode="after")
    def check_render(self) -> Self:
        if self.format not in FACET_TAGS["format"]:
            raise ValueError("choose a registered format")
        if self.theme is not None and (self.theme not in FACET_TAGS["theme"] or self.format not in ("html", "pdf")):
            raise ValueError("choose a registered theme for HTML or PDF only")
        return self


class BuiltFrom(_Record):
    commit: str | None = None
    sections: dict[str, Digest]


class FidelityRecord(_Record):
    verdict: Nonempty
    report: SafePath


class DerivedDoc(_Record):
    path: SafePath
    facets: Facets
    renders: list[DerivedRender] = []
    built_from: BuiltFrom
    hash: Digest
    fidelity: FidelityRecord | None = None


class RenderProducer(_Record):
    argv: list[Nonempty] = Field(min_length=1)
    outputs: list[SafePath] = []


class RenderArtifact(_Record):
    path: SafePath
    kind: Literal[*ARTIFACT_KINDS]
    sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    url: str | None = None
    viewport: str | None = None
    theme: str | None = None


class SampleGroup(_Record):
    family: Nonempty
    population_count: int = Field(ge=0)
    max_count: int = Field(ge=1)
    selected: UniquePaths

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if len(self.selected) > min(self.max_count, self.population_count):
            raise ValueError("limit selected paths to both max_count and population_count")
        return self


class ModelScope(_Record):
    full: UniquePaths = []
    sample: list[SampleGroup] = []


class DocsetScopes(_Record):
    mechanical_scope: list[SafePath] = []
    model_scope: ModelScope = Field(default_factory=ModelScope)


class DocsetManifest(_Record):
    schema_: str = Field(alias="schema", pattern=r"^clutch\.docset/1\.\d+$")
    canonical: CanonicalDoc
    derived: list[DerivedDoc] = []
    render_producer: RenderProducer | None = None
    render_artifacts: list[RenderArtifact] = []
    scopes: DocsetScopes | None = None

    @property
    def schema(self) -> str:
        return self.schema_

    @model_validator(mode="after")
    def check_paths(self) -> Self:
        _unique([self.canonical.path, *(doc.path for doc in self.derived)])
        _unique([artifact.path for artifact in self.render_artifacts])
        return self


def parse_docset(text: str) -> DocsetManifest:
    try:
        return DocsetManifest.model_validate(yaml.safe_load(text), extra="ignore")
    except (yaml.YAMLError, ValueError) as exc:
        raise DocsetError(f"repair the {DOCSET_SCHEMA} manifest: {exc}") from exc


def load_docset(path: Path) -> DocsetManifest:
    try:
        return parse_docset(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DocsetError(f"check {path}: {exc}") from exc


def dump_docset(manifest: DocsetManifest | dict) -> str:
    try:
        checked = DocsetManifest.model_validate(manifest, by_name=isinstance(manifest, DocsetManifest))
    except ValueError as exc:
        raise DocsetError(f"repair the {DOCSET_SCHEMA} manifest: {exc}") from exc
    if checked.schema != DOCSET_SCHEMA:
        raise DocsetError(f"write schema {DOCSET_SCHEMA}")
    return yaml.safe_dump(checked.model_dump(by_alias=True, exclude_none=True), sort_keys=False)


def write_docset(path: Path, manifest: DocsetManifest | dict) -> None:
    atomic_write(path, dump_docset(manifest))


def select_stratified_sample(candidates: list[str], *, max_count: int, density: dict[str, int | float] | None = None) -> list[str]:
    if max_count < 1:
        raise DocsetError("choose max_count >= 1")
    paths = sorted(set(candidates))
    if len(paths) <= max_count:
        return paths
    if density is None:
        first, last = paths[0], paths[-1]
    else:
        paths.sort(key=lambda path: density.get(path, 0))
        first = max(paths, key=lambda path: density.get(path, 0))
        last = paths[0]
    chosen = list(dict.fromkeys((first, last, paths[len(paths) // 2])))[:max_count]
    remaining = [path for path in paths if path not in chosen]
    count = max_count - len(chosen)
    for i in range(count):
        chosen.append(remaining[(2 * i + 1) * len(remaining) // (2 * count)])
    return chosen


def _file_hash(path: Path) -> str | None:
    try:
        return hash_bytes(path.read_bytes())
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise DocsetError(f"make {path} readable: {exc}") from exc


def docset_status(manifest_path: Path, *, scope: str | None = None) -> dict:
    manifest = load_docset(manifest_path)
    root = manifest_path.parent
    canonical = manifest.canonical
    source = root / canonical.path
    try:
        live = hash_markdown_sections(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        raise DocsetError(f"restore a readable UTF-8 canonical document at {source}: {exc}") from exc
    derived = []
    for doc in manifest.derived:
        stale = sorted(key for key, digest in doc.built_from.sections.items() if live.get(key) != digest)
        actual = _file_hash(root / doc.path)
        if actual is None:
            state = "missing"
        elif actual != doc.hash:
            state = "stale+diverged" if stale else "diverged"
        else:
            state = "stale" if stale else "current"
        derived.append({**doc.model_dump(include={"path", "facets", "fidelity"}), "state": state, "stale_sections": stale})
    artifacts = []
    for artifact in manifest.render_artifacts:
        actual = _file_hash(root / artifact.path)
        state = "missing" if actual is None else "current" if f"sha256:{actual}" == artifact.sha256 else "drifted"
        artifacts.append({**artifact.model_dump(), "state": state})
    return {
        "scope": scope,
        "docset_dir": str(root),
        "manifest_path": str(manifest_path),
        "canonical": {"path": canonical.path, "facets": canonical.facets, "section_count": len(live)},
        "derived": derived,
        "render_artifacts": artifacts,
        "scopes": manifest.scopes.model_dump() if manifest.scopes else None,
    }


def ensure_can_derive(derived_status: dict, *, discard_edits: bool = False) -> None:
    if derived_status["state"] in ("diverged", "stale+diverged") and not discard_edits:
        raise DocsetError(f"run clutch doc fold {derived_status['path']} or use --discard-edits to discard local changes")


def discover_docsets(*, cwd: Path, paths: list[Path] | None = None, workspace_dir: Path | None = None, project: str | None = None) -> list[tuple[str | None, Path]]:
    roots = []
    if paths:
        for path in paths:
            root = (cwd / path).resolve()
            if not root.is_dir() and not (root.name == "docset.yaml" and root.is_file()):
                raise DocsetError(f"choose an existing directory or docset.yaml file: {root}")
            roots.append((None, root))
    elif workspace_dir is not None:
        workspace = cwd / workspace_dir
        active = {p.slug: Path(p.root_path) for p in load_workspace(workspace).projects if p.active}
        if project is not None and project not in active:
            raise DocsetError(f"unknown project {project}, choose a registered active project: {', '.join(sorted(active)) or '(none)'}")
        roots.extend((slug, root / "docs") for slug, root in active.items() if project is None or slug == project)
        if project is None:
            roots.append(("workspace", workspace / "docs"))
    elif project is not None:
        raise DocsetError("supply --workspace or set CLUTCH_WORKSPACE with --project")
    else:
        roots.append((None, cwd / "docs"))
    found = set()
    for label, root in roots:
        for file in [root] if root.name == "docset.yaml" and root.is_file() else root.rglob("docset.yaml"):
            if file.is_file():
                found.add((label, file.resolve()))
    return sorted(found, key=lambda pair: (pair[0] or "", pair[1]))


def status_report(*, cwd: Path, paths: list[Path] | None = None, workspace_dir: Path | None = None, project: str | None = None) -> dict:
    found = discover_docsets(cwd=cwd, paths=paths, workspace_dir=workspace_dir, project=project)
    return {"docsets": [docset_status(path, scope=label) for label, path in found]}
