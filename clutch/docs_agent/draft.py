"""Draft canonical documents from declared sources and indexed topics."""

import glob
import json
import re
from collections.abc import Sequence
from pathlib import Path, PureWindowsPath

from pydantic import Field

from clutch import index
from clutch.artifacts import Finding, FrozenModel, NonBlank
from clutch.docs_agent.docset import DOCSET_SCHEMA, hash_markdown_sections, slugify_heading, write_docset
from clutch.docs_agent.facets import FACET_TAGS, FacetError, resolve_selection
from clutch.driver import Driver, LlmStage
from clutch.gates import GateReport
from clutch.llm import CONDUCT_FILE_BASENAMES, AgentEffort, AgentTier, IsolatedInput
from clutch.runner import SPECS_DIR
from clutch.specs import RenderOverBound, SpecError, load_spec, render, spec_relpath
from clutch.workspace import atomic_write


class DocDraftError(ValueError):
    """The sources, destination or model reply need correction."""


TYPE_REQUIRED_SECTIONS: dict[str, tuple[str, ...]] = dict.fromkeys(FACET_TAGS["type"], ())
TYPE_REQUIRED_SECTIONS["plan"] = ("Status", "Current state", "Target design", "Ticket breakdown", "Risks", "Open decisions")


class DraftReply(FrozenModel):
    markdown: NonBlank
    open_questions: list[NonBlank] = Field(default_factory=list)
    summary: NonBlank


class DraftResult(FrozenModel):
    docset_dir: str
    canonical_path: str
    manifest_path: str
    facets: dict[str, str]
    sections: dict[str, str]
    open_questions: list[str]
    summary: str
    sources: list[str]
    topic_hits: list[dict]


def check_required_sections(markdown: str, type_tag: str, *, open_questions: Sequence[str] = (), required_sections: Sequence[str] | None = None) -> list[Finding]:
    required = TYPE_REQUIRED_SECTIONS[type_tag] if required_sections is None else required_sections
    title = False
    sections = []
    fence = ""
    for line in markdown.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif opening := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = opening[1]
        elif heading := re.fullmatch(r" {0,3}(#{1,2})[ \t]+(\S.*?)\s*#*", line):
            if heading[1] == "#":
                title = True
            else:
                sections.append(slugify_heading(heading[2]))
    expected = [slugify_heading(name) for name in required]
    errors = []
    if required and [s for s in sections if s in expected] != expected:
        errors.append(Finding(code="doc_sections", message="Missing or reordered sections", paved_road="Include these ## headings in order: " + ", ".join(required)))
    elif not required and not (title and sections):
        errors.append(Finding(code="doc_sections", message="Missing Markdown structure", paved_road="Include a # title and a ## section outside code fences"))
    if open_questions and "open-decisions" not in sections:
        errors.append(Finding(code="doc_open_decisions", message="Unplaced open questions", paved_road="List unanswered questions under ## Open decisions"))
    return errors


def _conduct(path):
    return path.name.lower() in CONDUCT_FILE_BASENAMES or path.resolve().name.lower() in CONDUCT_FILE_BASENAMES


async def resolve_sources(
    from_items: Sequence[str], cwd: Path, fs, *, config=None, root=None, exec_=None, env=None, creator=None, connect=None, query_fn=None, topic_limit: int = 10, example_paths: Sequence[Path] = ()
):
    if not from_items:
        raise DocDraftError("Supply --from with a file, glob or indexed topic")
    files = {}
    hits = []
    seen = set()

    def stage(path, base, folder):
        if _conduct(path):
            raise DocDraftError(f"Omit conduct file {path} from sources and examples")
        name = path.relative_to(base).as_posix() if path.is_relative_to(base) else path.name
        key = f"{folder}/{name}"
        if key in files and files[key] != path:
            raise DocDraftError(f"Choose distinct input names for {path} and {files[key]}")
        files[key] = path

    for item in from_items:
        path = cwd / item
        if any(char in item for char in "*?["):
            matches = sorted(cwd / match for match in glob.iglob(item, root_dir=cwd, recursive=True) if (cwd / match).is_file())
            if not matches:
                raise DocDraftError(f"No files match {item}. Check the glob or supply an existing file")
            for match in matches:
                stage(match, cwd, "sources")
        elif path.is_file():
            stage(path, cwd, "sources")
        else:
            if config is None or root is None:
                raise DocDraftError("Supply loaded host config and repository root for topic queries or pass an existing file or glob")
            options = {} if connect is None else {"connect": connect}
            result = await (query_fn or index.query)(config, root, item, fs=fs, exec_=exec_, env=env, creator=creator, limit=topic_limit, **options)
            if result.outcome != "found":
                road = "Run clutch index build and retry" if result.outcome in ("no_index", "index_unreadable", "fulltext_unavailable") else "Choose another topic or an existing file"
                raise DocDraftError(f"{item}: {result.outcome}. {road}")
            usable = False
            for hit in result.hits:
                source = root / hit.path
                if _conduct(source) or not source.is_file() or not source.resolve().is_relative_to(root.resolve()):
                    continue
                usable = True
                if (item, hit.path) not in seen:
                    seen.add((item, hit.path))
                    stage(source, root, "sources")
                    hits.append(dict(topic=item, selector=hit.selector, path=hit.path, kind=hit.kind, purpose=hit.purpose, score=hit.score))
            if not usable:
                raise DocDraftError(f"No usable files for {item}. Run clutch index build or specify a file")

    sources = [key.removeprefix("sources/") for key in files]
    for example in example_paths:
        stage(cwd / example, cwd, "examples")
    inputs = []
    for key, path in files.items():
        try:
            content = fs.read_bytes(path)
            content.decode("utf-8")
            inputs.append(IsolatedInput(key, content))
        except (OSError, ValueError) as exc:
            raise DocDraftError(f"Supply a readable UTF-8 file with a safe path for {path}: {exc}") from exc
    if hits:
        if "sources/topic-hits.json" in files:
            raise DocDraftError("Rename topic-hits.json to avoid the topic manifest")
        inputs.append(IsolatedInput("sources/topic-hits.json", json.dumps(hits).encode()))
    return sources, hits, inputs


async def draft_document(
    driver: Driver,
    out_dir: Path,
    from_items: Sequence[str],
    cwd: Path,
    fs,
    *,
    type_tag: str = "plan",
    audience_tag: str = "developer",
    tone_tag: str = "default",
    example_paths: Sequence[Path] = (),
    canonical_name: str | None = None,
    overwrite: bool = False,
    config=None,
    root: Path | None = None,
    exec_=None,
    env=None,
    creator=None,
    connect=None,
    query_fn=None,
    specs_dir: Path | None = None,
    doc_specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
    subject: str | None = None,
) -> DraftResult:
    tags = dict(type=type_tag, audience=audience_tag, tone=tone_tag)
    try:
        trigger, facets = resolve_selection("create", tags, specs_dir=doc_specs_dir)
    except FacetError as exc:
        raise DocDraftError(f"{exc}. Choose tags from clutch doc facets") from exc
    name = canonical_name if canonical_name is not None else f"{type_tag}.md"
    if not name or name in (".", "..", "docset.yaml") or PureWindowsPath(name).name != name or "\0" in name:
        raise DocDraftError("Choose a single --canonical filename distinct from docset.yaml")
    canonical = out_dir / name
    manifest = out_dir / "docset.yaml"

    def check_targets():
        for path in (canonical, manifest):
            if not overwrite and (path.exists() or path.is_symlink()):
                raise DocDraftError(f"{path} already exists. Choose another --out or use --overwrite")

    check_targets()
    sources, hits, inputs = await resolve_sources(from_items, cwd, fs, config=config, root=root, exec_=exec_, env=env, creator=creator, connect=connect, query_fn=query_fn, example_paths=example_paths)
    fields = dict(
        trigger_instructions=trigger.body,
        facets="\n\n".join(f"{f.key}\n{f.body}" for f in facets),
        inputs_manifest=json.dumps(dict(files=[i.rel_path for i in inputs], required_sections=TYPE_REQUIRED_SECTIONS[type_tag])),
    )

    def prompt(_, findings):
        return render(spec, {**fields, "retry_findings": json.dumps([f.model_dump() for f in findings])})

    async def check(reply, _):
        errors = check_required_sections(reply.markdown, type_tag, open_questions=reply.open_questions)
        return GateReport(code="doc_draft", verdict="fail" if errors else "pass", findings=errors)

    try:
        spec = load_spec(((specs_dir or SPECS_DIR) / spec_relpath("doc_draft")).read_text())
        stage = LlmStage(surface="doc_draft", emits=DraftReply, gates=[], render=prompt, review=check, isolated=True)
        result = await driver.run(
            stage,
            None,
            ticket=None,
            subject=subject or str(canonical),
            attempt=1,
            run_seq=len(driver.journal.read()) + 1,
            workspace=cwd,
            tier=tier,
            effort=effort,
            stuck_budget=stuck_budget,
            expected_budget="surface",
            scope_fence=(),
            isolated_inputs=inputs,
        )
        if result.outcome != "ok" or result.artifact is None:
            raise DocDraftError(f"doc_draft failed ({result.outcome}). Check sources and provider and retry")
        reply = result.artifact
        sections = hash_markdown_sections(reply.markdown)
        check_targets()
        atomic_write(canonical, reply.markdown)
        write_docset(manifest, {"schema": DOCSET_SCHEMA, "canonical": dict(path=name, facets=tags, sections=sections), "derived": []})
    except (OSError, SpecError, RenderOverBound) as exc:
        raise DocDraftError(f"Check draft instructions, input size and output permissions: {exc}") from exc
    return DraftResult(
        docset_dir=str(out_dir),
        canonical_path=name,
        manifest_path=str(manifest),
        facets=tags,
        sections=sections,
        open_questions=reply.open_questions,
        summary=reply.summary,
        sources=sources,
        topic_hits=hits,
    )
