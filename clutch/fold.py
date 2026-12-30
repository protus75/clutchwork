"""Explicit synthesis of workspace roadmap rows from settled plans."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import yaml

from clutch.index import _extract
from clutch.tickets import KINDS, PRIORITIES

DEFAULT_DOC_SPECS_DIR = Path(__file__).parent / "specs" / "doc"
FACETS = {"type/plan": "facets/type/plan.md", "type/roadmap": "facets/type/roadmap.md"}
TRIGGERS = {"revise": "triggers/revise.md"}
TRIGGER_ALIASES = {"fold": "revise"}


class FoldError(ValueError):
    pass


@dataclass
class FacetDoc:
    key: str
    metadata: dict
    body: str


@dataclass
class DocSection:
    heading: str
    text: str
    content_hash: str


@dataclass
class FoldDoc:
    path: str
    project_slug: str | None
    sections: list[DocSection]


@dataclass
class FoldRowProposal:
    project_slug: str
    stem: str
    kind: str
    priority: str
    content: str
    milestone: str
    provenance: list[dict]
    owner: str = "roadmap"
    depends_on: tuple[str, ...] = ()
    runs_before: tuple[str, ...] = ()


@dataclass
class FoldInput:
    trigger: FacetDoc
    plan: FacetDoc
    roadmap: FacetDoc
    docs: list[FoldDoc]
    projects: list[str]
    index_hits: dict
    roadmap_rows: list[dict]
    impromptu_rows: list[dict]
    milestone: str | None


def _load(key, registry, specs_dir, field):
    try:
        _, header, body = (specs_dir / registry[key]).read_text(encoding="utf-8").split("---", 2)
        metadata = yaml.safe_load(header)
        if not isinstance(metadata, dict) or metadata.get(field) != key:
            raise ValueError(key)
        return FacetDoc(key, metadata, body.strip())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise FoldError(f"Check {registry[key]} frontmatter and contents") from exc


def load_facet(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR):
    if key not in FACETS:
        raise FoldError(f"Choose a facet from {', '.join(FACETS)}")
    return _load(key, FACETS, specs_dir, "facet")


def load_trigger(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR):
    key = TRIGGER_ALIASES.get(key, key)
    if key not in TRIGGERS:
        raise FoldError(f"Choose a trigger from {', '.join([*TRIGGERS, *TRIGGER_ALIASES])}")
    return _load(key, TRIGGERS, specs_dir, "trigger")


def resolve_doc_scope(path, projects, workspace_dir):
    path = Path(path).resolve()
    if path.suffix == ".md" and path.is_file():
        for project in projects:
            if path.is_relative_to(Path(project["root_path"]).resolve() / "docs"):
                return project["slug"]
        if workspace_dir and path.is_relative_to(Path(workspace_dir).resolve() / "docs"):
            return None
    raise FoldError(f"Supply an existing Markdown file under project or workspace docs/: {path}")


def extract_sections(path, text):
    chunks = _extract(str(path), text.encode("utf-8"))[-1]
    return [DocSection(selector.removeprefix(f"{path}#"), chunk, hashlib.sha256(chunk.encode()).hexdigest()) for _, selector, chunk, _ in chunks or [(path, "", text, 0)]]


def query_project_index(project_root, queries, *, limit=5, connect=duckdb.connect, index_path=None):
    path = index_path or Path(project_root) / ".clutch/index.duckdb"
    query = " ".join(queries)
    if not path.is_file() or not query.strip():
        return []
    source = " FROM chunks c JOIN files f ON c.path=f.path"
    try:
        conn = connect(str(path), read_only=True)
        try:
            try:
                rows = conn.execute(
                    "SELECT c.selector,c.text,fts_main_chunks.match_bm25(c.selector, ?) AS score" + source + " WHERE score > 0 ORDER BY score DESC,c.selector LIMIT ?", [query, limit]
                ).fetchall()
            except duckdb.Error:
                terms = set(re.findall(r"\w+", query.lower()))
                rows = []
                for selector, text in conn.execute("SELECT c.selector,c.text" + source).fetchall():
                    score = len(terms.intersection(re.findall(r"\w+", (selector + " " + text).lower())))
                    if score:
                        rows.append((selector, text, score))
                rows.sort(key=lambda r: (-r[2], r[0]))
            return [dict(selector=s, text=t, score=n) for s, t, n in rows[:limit]]
        finally:
            conn.close()
    except OSError, duckdb.Error:
        return []


def build_fold_prompt(fold_input):
    return json.dumps(asdict(fold_input), ensure_ascii=False, indent=2)


def _tables(section):
    headers = None
    fenced = False
    for line in section.text.splitlines():
        line = line.strip()
        if line.startswith("```"):
            fenced = not fenced
        if fenced or not line.startswith("|"):
            headers = None
            continue
        cells = [c.strip().strip("`") for c in line[1:].removesuffix("|").split("|")]
        if "Stem" in cells and "Kind" in cells:
            headers = cells
        elif headers and not re.fullmatch(":?-+:?", cells[0]):
            if len(cells) != len(headers):
                raise FoldError(f"Match the table columns in {section.heading}")
            yield dict(zip(headers, cells))


def default_synthesize(fold_input):
    proposals = []
    for doc in fold_input.docs:
        for section in doc.sections:
            for row in _tables(section):
                slug = row.get("Project") or doc.project_slug
                if not slug:
                    raise FoldError(f"Supply Project in {doc.path}")
                edges = {}
                for field, column in (("depends_on", "Depends on"), ("runs_before", "Runs before")):
                    edges[field] = tuple(x.strip("`") for x in re.split(r"[,\s]+", row.get(column, "")) if x and x not in ("-", "—", "none"))
                proposals.append(
                    FoldRowProposal(
                        slug,
                        row["Stem"],
                        row["Kind"],
                        row.get("P", ""),
                        row.get("Content", row.get("Deliverable", row.get("Discriminating check", ""))),
                        fold_input.milestone or row.get("Phase") or section.heading or "default",
                        [dict(doc_path=doc.path, heading=section.heading, content_hash=section.content_hash)],
                        owner=row.get("Owner") or "roadmap",
                        **edges,
                    )
                )
    return proposals


def fold_documents(*, db, paths, workspace_dir=None, dry_run=False, milestone=None, synthesize_fn=None, specs_dir=DEFAULT_DOC_SPECS_DIR, index_connect=duckdb.connect, request_id=None):
    if not paths:
        raise FoldError("Supply at least one plan path")
    projects = db.list_projects()
    docs = []
    for path in paths:
        path = Path(path).resolve()
        slug = resolve_doc_scope(path, projects, workspace_dir)
        try:
            docs.append(FoldDoc(str(path), slug, extract_sections(path, path.read_bytes().decode())))
        except (OSError, UnicodeError) as exc:
            raise FoldError(f"Supply a readable UTF-8 plan: {path}") from exc
    hits = {}
    for project in projects:
        queries = [s.heading or s.text for doc in docs if doc.project_slug in (None, project["slug"]) for s in doc.sections]
        if queries:
            hits[project["slug"]] = query_project_index(project["root_path"], queries, connect=index_connect)
    slugs = [p["slug"] for p in projects]
    data = FoldInput(
        load_trigger("fold", specs_dir=specs_dir),
        load_facet("type/plan", specs_dir=specs_dir),
        load_facet("type/roadmap", specs_dir=specs_dir),
        docs,
        slugs,
        hits,
        [r for r in db.list_roadmap_rows() if r["state"] not in ("merged", "already_satisfied")],
        [r for r in db.list_impromptu_rows() if r["state"] not in ("merged", "already_satisfied")],
        milestone,
    )
    sections = {d.path: {s.heading: s.content_hash for s in d.sections} for d in docs}
    changes = {}
    for proposal in (synthesize_fn or default_synthesize)(data):
        row = asdict(proposal)
        slug = proposal.project_slug
        key = slug, proposal.stem
        if (
            key in changes
            or slug not in slugs
            or proposal.kind not in KINDS
            or proposal.priority not in PRIORITIES
            or not proposal.stem.strip()
            or not proposal.content.strip()
            or not proposal.milestone.strip()
            or "\n" in proposal.milestone
        ):
            raise FoldError(f"Supply unique project/stem, valid kind, priority, milestone and content: {key}")
        if not proposal.provenance or any(sections.get(p["doc_path"], {}).get(p["heading"]) != p["content_hash"] for p in proposal.provenance):
            raise FoldError(f"Trace {key} to a folded section")
        for field in ("depends_on", "runs_before"):
            targets = set()
            for ref in row[field]:
                project, sep, name = ref.partition(":")
                if not sep:
                    project, name = slug, ref
                if project not in slugs or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
                    raise FoldError(f"Use stem or registered project:stem for {ref}")
                targets.add((project, name))
            row[field] = [n if p == slug else f"{p}:{n}" for p, n in sorted(targets)]
        changes[key] = row
    params = dict(proposals=list(changes.values()), changed_sections=sections)
    result = db.preview_roadmap_fold(**params) if dry_run else db.apply_roadmap_fold(**params, request_id=request_id)
    return dict(result, dry_run=dry_run)
