"""Pure selection and aggregation of independent panel replies."""

from collections import Counter
from typing import Literal, Protocol, Sequence, TypeVar

from pydantic import Field

from clutch.artifacts import Finding, FrozenModel, NonBlank

DIAGNOSIS_ORDER = ("escalate", "abandon-human", "split", "reject", "retry")
TRIAGE_ORDER = ("declined", "tombstone", "author")


class PanelMember(FrozenModel):
    provider: NonBlank
    model: NonBlank
    verdict: NonBlank | None = None


class DroppedMember(FrozenModel):
    index: int
    failure_class: NonBlank


class MergedFinding(FrozenModel):
    finding: Finding
    agreement: NonBlank
    members: list[int]
    affected_paths: list[str] = Field(default_factory=list)


class PanelFacts(FrozenModel):
    combiner: Literal["findings-union", "majority-verdict", "best-of-n"]
    member_count: int
    members: list[PanelMember]
    verdict_counts: dict[str, int]
    dropped: list[DroppedMember] = Field(default_factory=list)
    merged: list[MergedFinding] = Field(default_factory=list)
    kept_index: int | None = None
    agreement_kind: Literal["samples", "models"]


def _facts(combiner, members, dropped, *, merged=None, kept_index=None):
    return PanelFacts(
        combiner=combiner,
        member_count=len(members) + len(dropped),
        members=members,
        verdict_counts=dict(Counter(member.verdict for member in members if member.verdict is not None)),
        dropped=dropped,
        merged=merged or [],
        kept_index=kept_index,
        agreement_kind="samples" if len({(m.provider, m.model) for m in members}) == 1 else "models",
    )


class _FindingReply(Protocol):
    @property
    def verdict(self) -> str | None: ...
    @property
    def summary(self) -> str: ...
    @property
    def findings(self) -> Sequence[Finding]: ...


FindingReply = TypeVar("FindingReply", bound=_FindingReply)


def findings_union(
    replies: Sequence[FindingReply], members: list[PanelMember], dropped: list[DroppedMember] | None = None, *, rma_code: str | None = "ticket", verdict_order: Sequence[str] | None = None
) -> tuple[FindingReply, PanelFacts]:
    """Merge findings in reply order; member indexes refer to the supplied replies."""
    if not replies or len(replies) != len(members):
        raise ValueError("one member is required for each nonempty reply")
    groups: list[list[tuple[int, Finding]]] = []
    roots = {}
    for index, reply in enumerate(replies):
        for finding in reply.findings:
            if finding.root_path:
                key = finding.code, finding.root_path
                if key not in roots:
                    roots[key] = []
                    groups.append(roots[key])
                roots[key].append((index, finding))
                continue
            matching = [g for g in groups if (f := g[0][1]).root_path is None and (f.code, f.path) == (finding.code, finding.path)]
            target = next((g for g in matching if g[0][1].line == finding.line), None)
            if finding.line is None and matching:
                target = matching[0]
            elif target is None:
                target = next((g for g in matching if g[0][1].line is None), None)
            if target is None:
                target = []
                groups.append(target)
            target.append((index, finding))

    merged = []
    for group in groups:
        first = group[0][1]
        indexes = list(dict.fromkeys(i for i, _ in group))
        paths = []
        messages = []
        for _, f in group:
            prefix = ""
            if f.root_path and f.path and f.path != f.root_path:
                prefix = f"{f.path}: "
                if f.path not in paths:
                    paths.append(f.path)
            messages.append(prefix + f.message)
        update = {"message": "\n".join(dict.fromkeys(messages))}
        if first.root_path:
            count = max(len(paths), max(f.affected_count or 1 for _, f in group))
            line = first.line if len({(f.path, f.line) for _, f in group}) == 1 else None
            update.update(scope="systemic", path=first.root_path, line=line, affected_count=count)
        merged.append(MergedFinding(finding=first.model_copy(update=update), agreement=f"{len(indexes)}/{len(replies)}", members=indexes, affected_paths=paths))
    votes = [reply.verdict for reply in replies if reply.verdict is not None]
    order = verdict_order if verdict_order is not None else ("rma", "snag", "approve")
    verdict = min(votes, key=order.index, default=None)
    findings = [item.finding for item in merged if verdict != "rma" or rma_code is None or item.finding.code == rma_code]
    combined = type(replies[0])(verdict=verdict, summary="\n".join(reply.summary for reply in replies), findings=findings)
    return combined, _facts("findings-union", members, dropped or [], merged=merged)


class _Verdict(Protocol):
    verdict: str


Reply = TypeVar("Reply", bound=_Verdict)


def majority_verdict(replies: Sequence[Reply], safer_first: Sequence[str], members: list[PanelMember], dropped: list[DroppedMember] | None = None) -> tuple[Reply, PanelFacts]:
    if not replies or len(replies) != len(members):
        raise ValueError("one member is required for each nonempty reply")
    counts = Counter(reply.verdict for reply in replies)
    tied = {verdict for verdict, count in counts.items() if count == max(counts.values())}
    if len(tied) > 1:
        if not tied <= set(safer_first):
            raise ValueError("every tied verdict must occur in the safer-first order")
        winner = min(tied, key=safer_first.index)
    else:
        winner = next(iter(tied))
    return next(reply for reply in replies if reply.verdict == winner), _facts("majority-verdict", members, dropped or [])


class Candidate(FrozenModel):
    check_passed: bool
    soft_findings: int
    inserted_lines: int


def best_of_n(candidates: Sequence[Candidate], members: list[PanelMember], dropped: list[DroppedMember] | None = None) -> tuple[int | None, list[int], PanelFacts]:
    if len(candidates) != len(members):
        raise ValueError("one member is required for each candidate")
    passing = (i for i, candidate in enumerate(candidates) if candidate.check_passed)
    kept = min(passing, key=lambda i: (candidates[i].soft_findings, candidates[i].inserted_lines, i), default=None)
    return kept, [i for i in range(len(candidates)) if i != kept], _facts("best-of-n", members, dropped or [], kept_index=kept)
