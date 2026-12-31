"""Propose canonical edits in isolation and apply them only on owner acceptance."""

import difflib
import json
import re
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from clutch.artifacts import Finding, FrozenModel, NonBlank
from clutch.docs_agent.derive import _document_path
from clutch.docs_agent.docset import docset_status, dump_docset, hash_bytes, hash_markdown_sections, load_docset, slugify_heading, write_docset
from clutch.docs_agent.facets import DEFAULT_DOC_SPECS_DIR
from clutch.driver import Driver, LlmStage
from clutch.gates import GateReport
from clutch.llm import CONDUCT_FILE_BASENAMES, AgentEffort, AgentTier, IsolatedInput
from clutch.specs import RenderOverBound, SpecError, load_spec, render, spec_relpath
from clutch.workspace import atomic_write


class DocFoldError(ValueError):
    """The owner needs to correct an input or regenerate a proposal."""


class NotAppliedItem(FrozenModel):
    item: NonBlank
    reason: NonBlank


class FoldReply(FrozenModel):
    patch: str = ""
    meaning_changes: list[NonBlank] = []
    style_changes: list[NonBlank] = []
    not_applied: list[NotAppliedItem] = []
    refusals: list[NonBlank] = []
    summary: NonBlank


class FoldProposal(FrozenModel):
    kind: Literal["fold", "apply"]
    docset_dir: NonBlank
    manifest_path: NonBlank
    canonical_path: NonBlank
    canonical_hash: NonBlank
    source_path: NonBlank
    patch_path: NonBlank
    proposal_path: NonBlank
    meaning_changes: list[str] = []
    style_changes: list[str] = []
    not_applied: list[NotAppliedItem] = []
    refusals: list[str] = []
    summary: NonBlank


class AcceptResult(FrozenModel):
    docset_dir: str
    canonical_path: str
    canonical_hash: str
    sections_count: int
    stale_derived: list[str]


class RejectResult(FrozenModel):
    docset_dir: str
    canonical_path: str
    proposal_path: str
    patch_path: str


_MARKER = "\\ No newline at end of file\n"


def apply_unified_diff(original: str, patch: str) -> str:
    if not patch.strip():
        return original
    lines = patch.splitlines(keepends=True)
    if len(lines) < 3 or not re.fullmatch(r"--- \S.*", lines[0].rstrip()) or not re.fullmatch(r"\+\+\+ \S.*", lines[1].rstrip()):
        raise DocFoldError("Supply --- and +++ file headers followed by unified diff hunks")
    source = original.splitlines(keepends=True)
    output = []
    cursor = 0
    i = 2
    while i < len(lines):
        hunk = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?", lines[i].rstrip())
        if not hunk:
            raise DocFoldError("Use an @@ -start,count +start,count @@ hunk header")
        try:
            old, removed, new, added = map(int, hunk.groups("1"))
        except ValueError as exc:
            raise DocFoldError("Use line numbers and counts within the document") from exc
        start = old - int(removed > 0)
        if not cursor <= start <= len(source) or new - int(added > 0) != len(output) + start - cursor:
            raise DocFoldError("Correct the hunk offsets against the current canonical text")
        output.extend(source[cursor:start])
        cursor = start
        i += 1
        if not (removed or added):
            raise DocFoldError("Remove empty hunks")
        while removed or added:
            if i >= len(lines) or lines[i][0] not in " +-":
                raise DocFoldError("Complete the hunk with context, removal or addition lines")
            op, text = lines[i][0], lines[i][1:]
            i += 1
            if i < len(lines) and lines[i].rstrip() == _MARKER.rstrip():
                text = text.removesuffix("\n")
                i += 1
            if op != "+":
                if cursor >= len(source) or source[cursor] != text:
                    raise DocFoldError("Match context and removed lines exactly to the canonical document")
                cursor += 1
                removed -= 1
            if op != "-":
                output.append(text)
                added -= 1
            if min(removed, added) < 0:
                raise DocFoldError("Correct the hunk line counts")
    output.extend(source[cursor:])
    if any(not line.endswith(("\n", "\r")) for line in output[:-1]):
        raise DocFoldError("Mark only the final line as missing a newline")
    return "".join(output)


def _diff(before, after, name):
    parts = difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile=name, tofile=name)
    return "".join(line if line.endswith("\n") else line + "\n" + _MARKER for line in parts)


def ensure_refusals_in_markdown(markdown: str, refusals: Sequence[str]) -> str:
    if not refusals:
        return markdown
    lines = markdown.splitlines(True)
    level = 0
    fence = ""
    seen = set()
    end = len(lines)
    for index, line in enumerate(lines):
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif opening := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = opening[1]
        elif heading := re.match(r" {0,3}(#{1,6})[ \t]+(.*)", line):
            if len(heading[1]) <= level:
                end = index
                break
            if not level and "refusal" in slugify_heading(heading[2]):
                level = len(heading[1])
        elif level and (bullet := re.match(r"\s*[-*+]\s+(.+)", line)):
            seen.add(bullet[1].strip().casefold())
    missing = []
    for item in refusals:
        key = item.strip().casefold()
        if key not in seen:
            seen.add(key)
            missing.append("- " + item.strip())
    if not missing:
        return markdown
    nl = "\r\n" if "\r\n" in markdown else "\n"
    prefix = "".join(lines[:end])
    if prefix and not prefix.endswith("\n"):
        prefix += nl
    if not level:
        if prefix and not prefix.endswith(nl * 2):
            prefix += nl
        prefix += "## Refusals" + nl * 2
    return prefix + nl.join(missing) + nl + "".join(lines[end:])


def check_fold_reply(reply: FoldReply, *, canonical_text: str) -> list[Finding]:
    try:
        updated = ensure_refusals_in_markdown(apply_unified_diff(canonical_text, reply.patch), reply.refusals)
    except DocFoldError as exc:
        return [Finding(code="doc_patch", message="Invalid canonical patch", paved_road=str(exc))]
    errors = []
    if not hash_markdown_sections(updated):
        errors.append(Finding(code="doc_sections", message="No sections", paved_road="Keep ATX headings outside fenced code"))
    if updated != canonical_text and not (reply.meaning_changes or reply.style_changes or reply.refusals):
        errors.append(Finding(code="doc_change_classification", message="Unclassified edits", paved_road="List meaning_changes, style_changes or refusals"))
    if updated == canonical_text and not reply.not_applied:
        errors.append(Finding(code="doc_not_applied", message="Unexplained no-op", paved_road="Explain omitted items in not_applied"))
    return errors


@contextmanager
def _checked():
    try:
        yield
    except DocFoldError:
        raise
    except (OSError, ValueError, SpecError, RenderOverBound) as exc:
        raise DocFoldError(f"Check the docset, UTF-8 inputs and proposal files and retry: {exc}") from exc


def _manifest(path, source):
    if path is None:
        path = next((p / "docset.yaml" for p in source.absolute().parents if (p / "docset.yaml").is_file()), None)
        if path is None:
            raise DocFoldError("Provide a docset.yaml in the document directory or an ancestor")
    if path.is_dir():
        path /= "docset.yaml"
    if path.name != "docset.yaml" or path.is_symlink():
        raise DocFoldError("Use a regular docset.yaml file")
    return path.resolve()


def _artifacts(root, stem):
    patch = root / "reviews" / (stem + ".patch")
    proposal = patch.with_suffix(".proposal.json")
    if any(path.is_symlink() or path.resolve() != path for path in (root / "reviews", patch, proposal)):
        raise DocFoldError("Use a reviews directory and proposal files without symbolic links")
    return patch, proposal


async def fold_derived(
    driver: Driver,
    derived_path: Path,
    *,
    manifest_path: Path | None = None,
    base_text: str | None = None,
    clock: Callable[[], datetime] | None = None,
    specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
    subject: str | None = None,
) -> FoldProposal:
    with _checked():
        return await _propose(driver, "fold", derived_path, manifest_path, base_text, clock, specs_dir, tier, effort, stuck_budget, subject)


async def apply_review_report(
    driver: Driver,
    report_path: Path,
    *,
    manifest_path: Path | None = None,
    clock: Callable[[], datetime] | None = None,
    specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
    subject: str | None = None,
) -> FoldProposal:
    with _checked():
        return await _propose(driver, "apply", report_path, manifest_path, None, clock, specs_dir, tier, effort, stuck_budget, subject)


async def _propose(driver, mode, source, manifest_path, base_text, clock, specs_dir, tier, effort, stuck_budget, subject):
    path = _manifest(manifest_path, source)
    root = path.parent
    name = load_docset(path).canonical.path
    canonical = _document_path(root, name)
    if canonical == path:
        raise DocFoldError("Choose canonical Markdown distinct from docset.yaml")
    if source.name.lower() in CONDUCT_FILE_BASENAMES or source.resolve().name.lower() in CONDUCT_FILE_BASENAMES:
        raise DocFoldError("Omit conduct files from document inputs")
    staged = "review-report.md"
    if mode == "fold":
        staged = source.absolute().relative_to(root).as_posix()
        _document_path(root, staged)
        if not any(item["path"] == staged and item["state"] in ("diverged", "stale+diverged") for item in docset_status(path)["derived"]):
            raise DocFoldError("Choose a tracked diverged derived document from clutch doc status")
    data = canonical.read_bytes()
    text = data.decode()
    content = source.read_bytes()
    source_text = content.decode()
    inputs = [IsolatedInput(name, data), IsolatedInput(staged, content)]
    if base_text is not None:
        inputs.append(IsolatedInput("derived.diff", _diff(base_text, source_text, staged).encode()))
    if len({i.rel_path for i in inputs}) != len(inputs):
        raise DocFoldError("Choose document names distinct from review-report.md and derived.diff")
    specs = specs_dir or DEFAULT_DOC_SPECS_DIR.parent
    spec = load_spec((specs / spec_relpath("doc_fold")).read_text(encoding="utf-8"))

    def prompt(_, findings):
        return render(
            spec, dict(mode=mode, inputs_manifest=json.dumps(dict(canonical=name, source=staged, files=[i.rel_path for i in inputs])), retry_findings=json.dumps([f.model_dump() for f in findings]))
        )

    async def check(reply, _):
        errors = check_fold_reply(reply, canonical_text=text)
        return GateReport(code="doc_fold", verdict="fail" if errors else "pass", findings=errors)

    stage = LlmStage(surface="doc_fold", emits=FoldReply, gates=[], render=prompt, review=check, isolated=True)
    result = await driver.run(
        stage,
        None,
        ticket=None,
        subject=subject or source.name,
        attempt=1,
        run_seq=len(driver.journal.read()) + 1,
        workspace=specs,
        tier=tier,
        effort=effort,
        stuck_budget=stuck_budget,
        expected_budget="surface",
        scope_fence=(),
        isolated_inputs=inputs,
    )
    if result.outcome != "ok":
        raise DocFoldError(f"doc_fold failed ({result.outcome}). Check inputs and provider and retry. " + " ".join(f.paved_road for f in result.findings))
    reply = result.artifact
    updated = ensure_refusals_in_markdown(apply_unified_diff(text, reply.patch), reply.refusals)
    diff = _diff(text, updated, name)
    if apply_unified_diff(text, diff) != updated or canonical.read_bytes() != data:
        raise DocFoldError("Regenerate the proposal against the current canonical document")
    now = clock() if clock else datetime.now(UTC)
    patch, proposal = _artifacts(root, f"{now:%Y-%m-%d}-{mode}-{slugify_heading(source.stem)}")
    if patch.exists() and not proposal.exists():
        raise DocFoldError(f"Move the existing patch {patch} before regenerating")
    if proposal.exists():
        raise DocFoldError(f"Accept or reject the existing proposal {proposal} before regenerating")
    record = FoldProposal(
        kind=mode,
        docset_dir=str(root),
        manifest_path=path.name,
        canonical_path=name,
        canonical_hash=hash_bytes(data),
        source_path=str(source),
        patch_path=patch.relative_to(root).as_posix(),
        proposal_path=proposal.relative_to(root).as_posix(),
        **reply.model_dump(exclude={"patch"}),
    )
    atomic_write(patch, diff)
    atomic_write(proposal, record.model_dump_json(indent=2))
    return record


def _load(path):
    root = path.parent.parent.resolve()
    patch, proposal = _artifacts(root, path.name.removesuffix(".proposal.json"))
    if path.absolute() != proposal:
        raise DocFoldError("Select a .proposal.json file in the docset reviews directory")
    record = FoldProposal.model_validate_json(path.read_bytes())
    if (
        str(root) != record.docset_dir
        or record.proposal_path != proposal.relative_to(root).as_posix()
        or record.patch_path != patch.relative_to(root).as_posix()
        or record.manifest_path != "docset.yaml"
    ):
        raise DocFoldError("Use the original proposal and matching patch under the docset reviews directory")
    return record, root, patch


def accept_proposal(proposal_path: Path, *, patch_path: Path | None = None) -> AcceptResult:
    with _checked():
        record, root, patch = _load(proposal_path)
        path = _manifest(root / record.manifest_path, proposal_path)
        manifest = load_docset(path)
        canonical = _document_path(root, record.canonical_path)
        if canonical == path or manifest.canonical.path != record.canonical_path:
            raise DocFoldError("Regenerate the proposal for the manifest's canonical document")
        diff = (patch_path or patch).read_bytes().decode()
        data = canonical.read_bytes()
        if hash_bytes(data) != record.canonical_hash:
            raise DocFoldError("Canonical document changed. Reject this proposal and regenerate it")
        updated = apply_unified_diff(data.decode(), diff)
        sections = hash_markdown_sections(updated)
        if not sections:
            raise DocFoldError("Keep at least one ATX heading in the canonical document")
        manifest.canonical.sections = sections
        dump_docset(manifest)
        atomic_write(canonical, updated)
        write_docset(path, manifest)
        patch.unlink(missing_ok=True)
        proposal_path.unlink()
        stale = [item["path"] for item in docset_status(path)["derived"] if item["state"] in ("stale", "stale+diverged")]
        return AcceptResult(docset_dir=str(root), canonical_path=record.canonical_path, canonical_hash=hash_bytes(updated.encode()), sections_count=len(sections), stale_derived=stale)


def reject_proposal(proposal_path: Path) -> RejectResult:
    with _checked():
        record, root, patch = _load(proposal_path)
        patch.unlink(missing_ok=True)
        proposal_path.unlink()
        return RejectResult(docset_dir=str(root), canonical_path=record.canonical_path, proposal_path=record.proposal_path, patch_path=record.patch_path)
