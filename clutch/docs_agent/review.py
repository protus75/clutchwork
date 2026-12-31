"""Isolated document lens execution and review reports."""

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import Field

from clutch.artifacts import Finding, FrozenModel, NonBlank
from clutch.docs_agent.facets import DEFAULT_DOC_SPECS_DIR, FacetSpec, resolve_selection
from clutch.driver import Driver, LlmStage
from clutch.gates import GateReport
from clutch.llm import AgentEffort, AgentTier, IsolatedInput
from clutch.panel import PanelFacts, PanelMember, findings_union
from clutch.specs import load_spec, render, spec_relpath


class DocReviewError(ValueError):
    """A lens or its inputs need correction."""


class DocFinding(Finding):
    id: NonBlank
    location: NonBlank


class PanelistReply(FrozenModel):
    summary: NonBlank
    verdict: NonBlank | None = None
    findings: list[DocFinding]


class SynthesisCluster(Finding):
    location: NonBlank
    finding_ids: list[NonBlank] = Field(min_length=1)
    blocking: bool = False

    @property
    def agreement(self) -> int:
        return len({key.partition(":")[0] for key in self.finding_ids})


class DroppedFinding(FrozenModel):
    finding_id: NonBlank
    reason: NonBlank


class SynthesisReply(FrozenModel):
    summary: NonBlank
    verdict: NonBlank | None = None
    clusters: list[SynthesisCluster]
    findability: list[SynthesisCluster] = []
    low_confidence: list[SynthesisCluster] = []
    dropped: list[DroppedFinding] = []
    disagreements: list[NonBlank] = []

    @property
    def all_clusters(self):
        return [*self.clusters, *self.findability, *self.low_confidence]


class StageTrace(FrozenModel):
    role: NonBlank
    members: list[PanelMember]
    panel: PanelFacts | None
    verdict: NonBlank | None


class DocReviewReport(SynthesisReply):
    lens: NonBlank
    document_name: NonBlank
    verdict: NonBlank
    stages: list[StageTrace]
    findings: list[DocFinding] = []


def parse_lens_sections(facet: FacetSpec) -> tuple[dict[str, str], dict[str, str]]:
    roles, schemas = {}, {}
    for section in re.split(r"(?m)^## ", facet.body)[1:]:
        heading, _, body = section.partition("\n")
        kind, _, role = heading.partition(":")
        if kind in ("Role", "Schema"):
            (roles if kind == "Role" else schemas)[role.strip()] = body.strip()
    for stage in facet.stages:
        if not roles.get(stage["role"]):
            raise DocReviewError(f"Add a nonempty ## Role: {stage['role']} section to {facet.key}")
    return roles, schemas


def check_locations(findings_or_clusters, document_text: str) -> list[Finding]:
    lines = document_text.splitlines()
    headings = set()
    fence = None
    for i, line in enumerate(lines):
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = None
            continue
        elif marker := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = marker[1]
            continue
        elif heading := re.match(r" {0,3}#{1,6}\s+(.+)", line):
            title = re.sub(r"\s+#+$", "", heading[1].strip()).casefold()
        elif i and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line) and lines[i - 1].strip():
            title = lines[i - 1].strip().casefold()
        else:
            continue
        headings.update((title, re.sub(r"[^\w -]", "", title).replace(" ", "-")))
    errors = []
    for item in findings_or_clusters:
        value = item.location.casefold()
        if value.lstrip("#").strip() in headings:
            continue
        match = re.fullmatch(r"(?:lines?\s+|l)?(\d+)(?:\s*[-–]\s*l?(\d+))?", value)
        if match and 1 <= int(match[1]) <= int(match[2] or match[1]) <= len(lines):
            continue
        errors.append(Finding(code="doc_location", message=f"Unknown location {item.location}", paved_road=f"Cite a heading or lines within 1..{len(lines)}"))
    return errors


def check_verdict(verdict: str | None, allowed: Sequence[str], *, required: bool) -> list[Finding]:
    if (verdict is None and not required) or verdict in allowed:
        return []
    return [Finding(code="doc_verdict", message=f"Invalid verdict {verdict!r}", paved_road=f"Choose one of {list(allowed)}")]


def check_accounting(reply: SynthesisReply, expected_ids: Sequence[str]) -> list[Finding]:
    actual = Counter(key for cluster in reply.all_clusters for key in cluster.finding_ids)
    actual.update(item.finding_id for item in reply.dropped)
    expected = set(expected_ids)
    wrong = sorted(key for key in expected | actual.keys() if actual[key] != 1 or key not in expected)
    if wrong:
        return [Finding(code="doc_accounting", message=f"Missing, repeated or unknown ids {wrong}", paved_road="Use each supplied member finding id exactly once, including drops")]
    return []


def _stage(spec, role_prompt, schema, inputs, verdicts, final, document_text, expected_ids):
    emits = SynthesisReply if expected_ids is not None else PanelistReply
    manifest = dict(files=[item.rel_path for item in inputs], final=final, verdicts=verdicts)
    fields = dict(role_prompt=role_prompt, schema=schema + "\n" + json.dumps(emits.model_json_schema()), inputs_manifest=json.dumps(manifest))

    async def review(reply, _):
        errors = check_verdict(reply.verdict, verdicts, required=final)
        if isinstance(reply, SynthesisReply):
            errors.extend(check_locations(reply.all_clusters, document_text))
            errors.extend(check_accounting(reply, expected_ids))
        else:
            errors.extend(check_locations(reply.findings, document_text))
            if len({f.id for f in reply.findings}) != len(reply.findings):
                errors.append(Finding(code="doc_accounting", message="Repeated finding id", paved_road="Give each finding a distinct id"))
        return GateReport(code="doc_review", verdict="fail" if errors else "pass", findings=errors)

    def prompt(_, findings):
        return render(spec, {**fields, "retry_findings": json.dumps([f.model_dump() for f in findings])})

    return LlmStage(surface="doc_review", emits=emits, gates=[], render=prompt, review=review, isolated=True)


def _outputs(index, replies, panel):
    files, ids = [], []
    for idx, reply in enumerate(replies):
        data = reply.model_dump()
        for finding in data["findings"]:
            finding["id"] = f"m{idx}:{finding['id']}"
            ids.append(finding["id"])
        files.append(IsolatedInput(f"stage-{index}/member-{idx}.json", json.dumps(data, ensure_ascii=False).encode()))
    if panel:
        files.append(IsolatedInput(f"stage-{index}/panel-union.json", panel.model_dump_json().encode()))
    return files, ids


async def run_doc_review(
    driver: Driver,
    lens: str,
    document_name: str,
    document_text: str,
    *,
    params: Mapping[str, str] | None = None,
    render_artifacts: Sequence[IsolatedInput] = (),
    panel_count: int | None = None,
    extra_facets: Mapping[str, str] | None = None,
    specs_dir: Path | None = None,
    doc_specs_dir: Path | None = None,
    tier: AgentTier = "high",
    effort: AgentEffort = "high",
    stuck_budget: float = 600.0,
    subject: str | None = None,
) -> DocReviewReport:
    if panel_count is not None and panel_count < 2:
        raise DocReviewError("Set panel_count to at least 2 or omit it")
    if any(a.kind != "render_artifact" or a.sha256 != a.digest for a in render_artifacts):
        raise DocReviewError("Supply render_artifact inputs with matching sha256")
    document = [IsolatedInput(document_name, document_text.encode()), *render_artifacts]
    if any("reviews" in Path(item.rel_path.casefold()).parts for item in document):
        raise DocReviewError("Omit reviews/ reports and supply only the document and its renders")
    _, [facet] = resolve_selection("review", {"review": lens}, specs_dir=doc_specs_dir, extra_facets=extra_facets)
    roles, schemas = parse_lens_sections(facet)
    values = dict(params or {})
    for name, kind in facet.params.items():
        if kind == "document":
            values[name] = document_name
        elif kind == "required" and not values.get(name, "").strip():
            raise DocReviewError(f"Supply required parameter {name} for {facet.key}")
    root = specs_dir or DEFAULT_DOC_SPECS_DIR.parent
    spec = load_spec((root / spec_relpath("doc_review")).read_text(encoding="utf-8"))
    traces, outputs = [], {}
    sequence = len(driver.journal.read()) + 1
    for index, declaration in enumerate(facet.stages):
        role = declaration["role"]
        final = index == len(facet.stages) - 1
        count = declaration["count"]
        if count > 1 and panel_count is not None:
            count = panel_count
        if not declaration["isolated"]:
            raise DocReviewError(f"Set isolated to true for {role}")
        inputs, ids = [], []
        synthesis = False
        for source in declaration["sees"]:
            if source == "document":
                inputs.extend(document)
            elif source in outputs:
                files, keys = outputs[source]
                inputs.extend(files)
                ids.extend(keys)
                synthesis = final
            else:
                raise DocReviewError(f"Replace {source} with document or an earlier stage.<k>")
        if synthesis and (count != 1 or len(ids) != len(set(ids))):
            raise DocReviewError("Use one synthesis role and distinct input finding ids")
        prompt = re.sub(r"<([^<>]+)>", lambda m: values.get(m[1], m[0]), roles[role])
        stage = _stage(spec, prompt, schemas.get(role, ""), inputs, facet.verdicts, final, document_text, ids if synthesis else None)
        kwargs = dict(
            ticket=None,
            subject=subject or document_name,
            attempt=index + 1,
            run_seq=sequence,
            workspace=root,
            tier=tier,
            effort=effort,
            stuck_budget=stuck_budget,
            expected_budget="surface",
            scope_fence=(),
            isolated_inputs=inputs,
        )
        if count > 1:
            result = await driver.run_panel(stage, None, size=count, **kwargs)
            results = result.members
            if not results:
                raise DocReviewError(f"All {role} members dropped. Check provider availability and retry")
        else:
            results = [await driver.run(stage, None, **kwargs)]
        for member in results:
            if member.outcome != "ok":
                raise DocReviewError(f"{role} failed ({member.outcome}). Check stage inputs and retry. " + " ".join(f.paved_road for f in member.findings))
        replies = [member.artifact for member in results]
        members = [PanelMember(provider=m.cost.provider, model=m.cost.model, verdict=m.artifact.verdict) for m in results]
        combined, panel = replies[0], None
        if count > 1:
            combined, panel = findings_union(replies, members, result.dropped, verdict_order=facet.verdicts, rma_code=None)
        traces.append(StageTrace(role=role, members=members, panel=panel, verdict=combined.verdict))
        if not final:
            outputs[f"stage.{index}"] = _outputs(index, replies, panel)

    data = combined.model_dump()
    if isinstance(combined, SynthesisReply):
        data["clusters"] = sorted(combined.clusters, key=lambda c: (not c.blocking, -c.agreement))
    else:
        data["clusters"] = []
    return DocReviewReport(lens=facet.tag, document_name=document_name, stages=traces, **data)


def render_report_markdown(report: DocReviewReport) -> str:
    lines = [f"# {report.lens} review of {report.document_name}", "", f"Verdict: {report.verdict}", "", report.summary]
    for trace in report.stages:
        lines.extend(["", f"## {trace.role}", ""])
        if trace.panel:
            lines.extend([f"Agreement: {trace.panel.agreement_kind}", ""])
        lines.extend(["| Provider | Model | Verdict |", "| --- | --- | --- |"])
        lines.extend(f"| {m.provider} | {m.model} | {m.verdict or '-'} |" for m in trace.members)

    def add(item, agreement, location):
        root = f" (root: {item.root_path})" if item.root_path else ""
        if item.affected_count is not None:
            root += f" (affected: {item.affected_count})"
        flag = " **Blocking**" if isinstance(item, SynthesisCluster) and item.blocking else ""
        lines.append(f"- [{agreement}]{flag} {location}{root} — {item.message} — {item.paved_road}")

    for title, items in (("Ranked clusters", report.clusters), ("Findability", report.findability), ("Low confidence", report.low_confidence)):
        lines.extend(["", f"## {title}", ""])
        for cluster in items:
            add(cluster, cluster.agreement, cluster.location)
        if items is report.clusters and report.findings:
            panel = report.stages[-1].panel
            for i, finding in enumerate(report.findings):
                add(finding, panel.merged[i].agreement if panel else "1/1", finding.location)
    lines.extend(["", "## Dropped findings", ""])
    lines.extend(f"- {item.finding_id} — {item.reason}" for item in report.dropped)
    lines.extend(["", "## Disagreements", ""])
    lines.extend(f"- {text}" for text in report.disagreements)
    return "\n".join(lines) + "\n"
