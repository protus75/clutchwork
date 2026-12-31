"""Derive a document and audit its fidelity before recording provenance."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Literal

from pydantic import Field, field_validator

from clutch.artifacts import Finding, FrozenModel, NonBlank
from clutch.docs_agent import review
from clutch.docs_agent.docset import (
    BuiltFrom,
    DerivedDoc,
    DocsetError,
    FidelityRecord,
    docset_status,
    dump_docset,
    ensure_can_derive,
    hash_bytes,
    hash_markdown_sections,
    load_docset,
    slugify_heading,
    write_docset,
)
from clutch.docs_agent.facets import DEFAULT_DOC_SPECS_DIR, load_facet, resolve_selection
from clutch.docs_agent.review import DocFinding, DocReviewReport, PanelistReply, StageTrace, check_protected_regions, parse_lens_sections, render_report_markdown
from clutch.driver import Driver, LlmStage
from clutch.gates import GateReport
from clutch.llm import CONDUCT_FILE_BASENAMES, AgentEffort, AgentTier, IsolatedInput
from clutch.panel import PanelMember
from clutch.specs import RenderOverBound, SpecError, load_spec, render, spec_relpath
from clutch.workspace import atomic_write


class DocDeriveError(ValueError):
    """The document set, inputs or model reply need correction."""


DeriveClass = Literal["form_only", "audience_change"]
FORM_ONLY_FIDELITY_CODES: frozenset[str] = frozenset({"DROPPED", "ALTERED", "INVENTED", "RESOLVED AMBIGUITY", "VERBATIM VIOLATION", "BROKEN REFERENCE"})
AUDIENCE_CHANGE_FIDELITY_CODES: frozenset[str] = frozenset({"INVENTED", "ALTERED", "RESOLVED AMBIGUITY"})


class DeriveReply(FrozenModel):
    markdown: NonBlank
    used_sections: list[NonBlank] = Field(min_length=1)
    summary: NonBlank

    @field_validator("markdown", mode="wrap")
    @classmethod
    def preserve_whitespace(cls, value, handler):
        handler(value)
        return value


class DeriveResult(FrozenModel):
    docset_dir: str
    derived_path: str
    manifest_path: str
    facets: dict[str, str]
    derive_class: DeriveClass
    used_sections: list[str]
    fidelity_verdict: NonBlank
    fidelity_report: NonBlank
    mechanical_findings: list[Finding] = []
    fidelity_findings: list[DocFinding] = []
    promotion_ready: bool
    summary: NonBlank


def classify_derive(canonical_facets: Mapping[str, str], target_facets: Mapping[str, str]) -> DeriveClass:
    if target_facets.get("type") == "spec" or target_facets.get("audience") == canonical_facets.get("audience"):
        return "form_only"
    return "audience_change"


def fidelity_codes_for(derive_class: DeriveClass) -> frozenset[str]:
    return FORM_ONLY_FIDELITY_CODES if derive_class == "form_only" else AUDIENCE_CHANGE_FIDELITY_CODES


def check_derived_reply(reply: DeriveReply, *, canonical_text: str, canonical_sections: Mapping[str, str], type_tag: str) -> list[Finding]:
    errors = []
    unknown = sorted(set(reply.used_sections) - canonical_sections.keys())
    if unknown:
        errors.append(Finding(code="doc_used_sections", message=f"Unknown sections {unknown}", paved_road="Use only slugs from canonical_sections"))
    headings = hash_markdown_sections(reply.markdown)
    if type_tag == "spec":
        expected = hash_markdown_sections(canonical_text)
        if [slug for slug in headings if slug in expected] != list(expected):
            errors.append(Finding(code="doc_sections", message="Missing or reordered spec headings", paved_road="Keep every canonical heading in source order"))
    elif not headings:
        errors.append(Finding(code="doc_sections", message="Missing Markdown headings", paved_road="Add an ATX heading outside code fences"))
    return errors


def can_promote_spec(result: DeriveResult, *, human_reviewed_diff: bool) -> bool:
    return result.facets.get("type") == "spec" and result.fidelity_verdict == "LOSSLESS" and not result.mechanical_findings and human_reviewed_diff is True


def _check_input(path: Path):
    if path.name.lower() in CONDUCT_FILE_BASENAMES or "reviews" in path.as_posix().lower().split("/"):
        raise DocDeriveError("Omit conduct files and reviews/ reports from document inputs")


def _document_path(root, name):
    if PureWindowsPath(name).anchor or any(part in ("", ".", "..") for part in name.split("/")) or "\\" in name or "\0" in name:
        raise DocDeriveError("Choose a safe relative POSIX file path within the docset")
    path = root / name
    _check_input(Path(name))
    if path.resolve() != root.resolve() / name:
        raise DocDeriveError("Choose a document path without symbolic links")
    return path


def _fidelity_stage(spec, facet, source, source_text, target, inputs, derive_class, mechanical):
    roles, schemas = parse_lens_sections(facet)
    prompt = roles["fidelity"].replace("<PLAN_PATH>", source).replace("<SPEC_PATH>", target)
    scope = "Audit this derivation using only the listed files. No compressor ledger or duplicate map is supplied. "
    if derive_class == "audience_change":
        scope += "Only INVENTED, ALTERED and RESOLVED AMBIGUITY count. Intentional omissions for the new audience are not DROPPED. Ignore protected diff instructions."
    else:
        scope += "Report protected-regions-diff.json violations as VERBATIM VIOLATION and choose LOSSY or LOSSY-MINOR if any exist."
    base = review._stage(spec, scope + "\n" + prompt, schemas["fidelity"], inputs, facet.verdicts, True, source_text, [], PanelistReply)
    allowed = fidelity_codes_for(derive_class)

    async def audit(reply, attempt):
        errors = (await base.review(reply, attempt)).findings
        codes = {finding.code for finding in reply.findings}
        if codes - allowed:
            errors.append(Finding(code="doc_fidelity_class", message=f"Invalid classes {sorted(codes - allowed)}", paved_road=f"Report only {sorted(allowed)}"))
        if mechanical and (reply.verdict == "LOSSLESS" or "VERBATIM VIOLATION" not in codes):
            errors.append(
                Finding(code="verbatim_violation", message="Protected blocks changed", paved_road="Report VERBATIM VIOLATION from protected-regions-diff.json and choose LOSSY or LOSSY-MINOR")
            )
        return GateReport(code="doc_review", verdict="fail" if errors else "pass", findings=errors)

    return replace(base, review=audit)


async def derive_document(
    driver: Driver,
    manifest_path: Path,
    type_tag: str,
    audience_tag: str,
    *,
    tone_tag: str = "default",
    out_path: str | None = None,
    example_paths: Sequence[Path] = (),
    discard_edits: bool = False,
    commit: str | None = None,
    clock: Callable[[], datetime] | None = None,
    extra_facets: Mapping[str, str] | None = None,
    specs_dir: Path | None = None,
    doc_specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
    subject: str | None = None,
) -> DeriveResult:
    specs = specs_dir or DEFAULT_DOC_SPECS_DIR.parent
    tags = dict(type=type_tag, audience=audience_tag, tone=tone_tag)

    def spec(surface):
        return load_spec((specs / spec_relpath(surface)).read_text(encoding="utf-8"))

    try:
        trigger, facets = resolve_selection("derive", tags, specs_dir=doc_specs_dir, extra_facets=extra_facets)
        if manifest_path.is_dir():
            manifest_path /= "docset.yaml"
        root = manifest_path.parent
        manifest = load_docset(manifest_path)
        canonical = manifest.canonical
        source = _document_path(root, canonical.path)
        kind = classify_derive(canonical.facets, tags)
        target = out_path if out_path is not None else (f"{type_tag}.md" if kind == "form_only" else f"{type_tag}.{audience_tag}.md")
        destination = _document_path(root, target)
        if destination in (source, manifest_path):
            raise DocDeriveError("Use --out to choose a file distinct from the canonical document and manifest")
        status = docset_status(manifest_path)
        for item in status["derived"]:
            if Path(item["path"]) == Path(target):
                ensure_can_derive(item, discard_edits=discard_edits)
        text = source.read_bytes().decode("utf-8")
        sections = hash_markdown_sections(text)
        if not sections:
            raise DocDeriveError("Add ATX headings to the canonical document outside code fences")
        original = IsolatedInput(canonical.path, text.encode())
        inputs = [original]
        for example in example_paths:
            _check_input(example)
            _check_input(example.resolve())
            inputs.append(IsolatedInput(f"examples/{example.name}", example.read_bytes()))

        sequence = len(driver.journal.read()) + 1

        async def run(stage, attempt, files):
            result = await driver.run(
                stage,
                None,
                ticket=None,
                subject=subject or target,
                attempt=attempt,
                run_seq=sequence,
                workspace=specs,
                tier=tier,
                effort=effort,
                stuck_budget=stuck_budget,
                expected_budget="surface",
                scope_fence=(),
                isolated_inputs=files,
            )
            if result.outcome != "ok":
                roads = " ".join(f.paved_road for f in result.findings)
                raise DocDeriveError(f"{stage.surface} failed ({result.outcome}). Check the inputs and provider and retry. {roads}")
            return result

        derive_spec = spec("doc_derive")
        fields = dict(
            trigger_instructions=trigger.body,
            facets="\n\n".join(f"{f.key}\n{f.body}" for f in facets),
            canonical_sections=json.dumps(list(sections)),
            inputs_manifest=json.dumps(dict(canonical=canonical.path, examples=[i.rel_path for i in inputs[1:]])),
        )

        def prompt(_, findings):
            return render(derive_spec, {**fields, "retry_findings": json.dumps([f.model_dump() for f in findings])})

        async def check(reply, _):
            errors = check_derived_reply(reply, canonical_text=text, canonical_sections=sections, type_tag=type_tag)
            return GateReport(code="doc_derive", verdict="fail" if errors else "pass", findings=errors)

        stage = LlmStage(surface="doc_derive", emits=DeriveReply, gates=[], render=prompt, review=check, isolated=True)
        draft = (await run(stage, 1, inputs)).artifact
        derived_bytes = draft.markdown.encode()
        audit_inputs = [original, IsolatedInput(target, derived_bytes)]
        mechanical = []
        if kind == "form_only":
            mechanical = check_protected_regions(text, draft.markdown)
            audit_inputs.append(IsolatedInput("protected-regions-diff.json", json.dumps([f.model_dump() for f in mechanical]).encode()))
        compression = load_facet("review/compression", specs_dir=doc_specs_dir)
        audit = _fidelity_stage(spec("doc_review"), compression, canonical.path, text, target, audit_inputs, kind, mechanical)
        result = await run(audit, 2, audit_inputs)
        reply = result.artifact
        member = PanelMember(provider=result.cost.provider, model=result.cost.model, verdict=reply.verdict)
        trace = StageTrace(role="fidelity", members=[member], panel=None, verdict=reply.verdict)
        report = DocReviewReport(
            lens="fidelity",
            document_name=target,
            verdict=reply.verdict,
            summary=reply.summary,
            clusters=[],
            stages=[trace],
            draft_text=draft.markdown,
            mechanical_findings=mechanical,
            findings=reply.findings,
        )
        now = clock() if clock else datetime.now(UTC)
        report_path = f"reviews/{now:%Y-%m-%d}-fidelity-{slugify_heading(Path(target).stem)}.md"
        if (root / report_path).resolve() != root.resolve() / report_path:
            raise DocDeriveError("Use a reviews directory and report without symbolic links")
        canonical.sections = sections
        built = BuiltFrom(commit=commit, sections={slug: sections[slug] for slug in dict.fromkeys(draft.used_sections)})
        doc = DerivedDoc(path=target, facets=tags, built_from=built, hash=hash_bytes(derived_bytes), fidelity=FidelityRecord(verdict=reply.verdict, report=report_path))
        for index, old in enumerate(manifest.derived):
            if Path(old.path) == Path(target):
                doc.renders = old.renders
                manifest.derived[index] = doc
                break
        else:
            manifest.derived.append(doc)
        dump_docset(manifest)  # Validate the writable schema before replacing either artifact.
        atomic_write(root / report_path, render_report_markdown(report))
        atomic_write(destination, draft.markdown)
        write_docset(manifest_path, manifest)
        return DeriveResult(
            docset_dir=str(root),
            derived_path=target,
            manifest_path=str(manifest_path),
            facets=tags,
            derive_class=kind,
            used_sections=draft.used_sections,
            fidelity_verdict=reply.verdict,
            fidelity_report=report_path,
            mechanical_findings=mechanical,
            fidelity_findings=reply.findings,
            promotion_ready=type_tag == "spec" and reply.verdict == "LOSSLESS" and not mechanical,
            summary=draft.summary,
        )
    except DocDeriveError:
        raise
    except (OSError, ValueError, SpecError, RenderOverBound) as exc:
        raise DocDeriveError(f"Check the docset, input files and specifications and retry: {exc}") from exc


class StaleDeriveResult(FrozenModel):
    docset_dir: str
    manifest_path: str
    rebuilt: list[DeriveResult] = []
    skipped_current: list[str] = []


async def derive_stale_documents(
    driver: Driver,
    manifest_path: Path,
    *,
    discard_edits: bool = False,
    commit: str | None = None,
    clock: Callable[[], datetime] | None = None,
    extra_facets: Mapping[str, str] | None = None,
    specs_dir: Path | None = None,
    doc_specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
) -> StaleDeriveResult:
    if manifest_path.is_dir():
        manifest_path /= "docset.yaml"
    try:
        items = docset_status(manifest_path)["derived"]
        stale = [item for item in items if item["state"] in ("stale", "stale+diverged")]
        for item in stale:
            ensure_can_derive(item, discard_edits=discard_edits)
            if not {"type", "audience"} <= item["facets"].keys():
                raise DocDeriveError(f"Record type and audience facets for {item['path']} in {manifest_path}")
    except DocsetError as exc:
        raise DocDeriveError(str(exc)) from exc

    rebuilt = []
    for item in stale:
        tags = item["facets"]
        result = await derive_document(
            driver,
            manifest_path,
            tags["type"],
            tags["audience"],
            tone_tag=tags.get("tone", "default"),
            out_path=item["path"],
            discard_edits=discard_edits,
            commit=commit,
            clock=clock,
            extra_facets=extra_facets,
            specs_dir=specs_dir,
            doc_specs_dir=doc_specs_dir,
            tier=tier,
            effort=effort,
            stuck_budget=stuck_budget,
        )
        rebuilt.append(result)
    return StaleDeriveResult(docset_dir=str(manifest_path.parent), manifest_path=str(manifest_path), rebuilt=rebuilt, skipped_current=[item["path"] for item in items if item["state"] == "current"])
