"""Dry-run ticket authors and mechanical evidence for the Automatable lens."""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from itertools import combinations
from pathlib import Path
from typing import Literal
from uuid import uuid4

from clutch import requisition, tickets
from clutch.artifacts import Finding, FrozenModel, NonBlank
from clutch.docs_agent.review import DocReviewError, PanelistReply
from clutch.driver import Driver
from clutch.llm import AgentTier, IsolatedInput
from clutch.seams import FileSystem


class DraftTicket(FrozenModel):
    stem: NonBlank
    deliverable: NonBlank
    markdown: NonBlank


class OracleEntry(FrozenModel):
    ticket_stem: NonBlank
    criterion: NonBlank
    oracle: Literal["test", "command", "path-exists", "lint", "none"]
    how: NonBlank


class HumanGateEntry(FrozenModel):
    step: NonBlank
    section: NonBlank
    gate_class: Literal["credential", "external", "judgment", "data", "irreversible"]
    placement: NonBlank


class InventedDecisionEntry(FrozenModel):
    decision: NonBlank
    section: NonBlank
    chose: NonBlank
    decision_class: Literal["missing", "ambiguous", "contradictory", "deliberate-freedom"]


class AutomatableAuthorReply(PanelistReply):
    tickets: list[DraftTicket]
    oracle_ledger: list[OracleEntry]
    human_gate_ledger: list[HumanGateEntry]
    invented_decisions_ledger: list[InventedDecisionEntry]


class TicketLintRecord(FrozenModel):
    stem: str
    deliverable: str
    lint_clean: bool
    findings: list[Finding]
    oracle_counts: dict[str, int]
    review_verdict: str | None
    review_findings: list[Finding]


class AuthorSetLintFacts(FrozenModel):
    tickets: list[TicketLintRecord]
    ticket_count: int
    lint_clean_count: int
    oracle_counts: dict[str, int]
    human_gate_counts: dict[str, int]
    overlapping_pairs: list[tuple[str, str]]
    overlap_count: int


class AutomatableMechanicalFacts(FrozenModel):
    author_sets: list[AuthorSetLintFacts]
    guide_sha256: str | None
    deliverable_coverage: dict[str, int]
    automation_ratio: float


def build_authoring_contract(*, guide_text: str | None = None) -> tuple[IsolatedInput, str]:
    if guide_text is None:
        guide = Path(__file__).resolve().parents[1] / "docs/host-authoring.md"
        guide_text = "\n\n".join([guide.read_text(encoding="utf-8"), *(tickets.template(kind) for kind in tickets.KINDS)])
    data = guide_text.encode()
    return IsolatedInput("authoring-contract.md", data), hashlib.sha256(data).hexdigest()


def _coverage(author_sets):
    coverage = Counter()
    for author in author_sets:
        clean = defaultdict(lambda: True)
        for ticket in author.tickets:
            counts = ticket.oracle_counts
            clean[ticket.deliverable.strip().casefold()] &= ticket.lint_clean and sum(counts.values()) > 0 and not counts.get("none")
        for key, eligible in clean.items():
            coverage[key] += int(eligible)
    return coverage


def compute_automation_ratio(author_sets: Sequence[AuthorSetLintFacts]) -> float:
    coverage = _coverage(author_sets)
    threshold = min(2, len(author_sets))
    return sum(count >= threshold for count in coverage.values()) / len(coverage) if coverage else 0.0


def _lint_set(drafts, repo):
    stems = {d.stem for d in drafts}
    parsed = []
    for draft in drafts:
        ticket, _ = tickets.lint_memory(draft.stem, draft.markdown, repo=repo, known_stems=stems, evidence=False)
        if ticket is not None:
            parsed.append(ticket)
    graphs = ({t.stem: t.depends for t in parsed}, {t.stem: t.runs_before for t in parsed})
    results = [tickets.lint_memory(d.stem, d.markdown, repo=repo, known_stems=stems, graphs=graphs, evidence=False) for d in drafts]
    pairs = [(a.stem, b.stem) for a, b in combinations(sorted(parsed, key=lambda t: t.stem), 2) if tickets.fences_overlap(a, b, shared=(), rerun=())]
    return results, pairs


async def run_ticket_lint_stage(
    *,
    index: int,
    role: str,
    inputs: Sequence[IsolatedInput],
    prior_replies: Mapping[str, Sequence[PanelistReply]],
    document_name: str,
    document_text: str,
    repo: Path | None,
    scratch_root: Path | None,
    fs: FileSystem,
    deep: bool,
    driver: Driver,
    specs_dir: Path,
    tier: AgentTier,
    run_seq: int,
    guide_sha256: str | None,
) -> tuple[list[IsolatedInput], dict[str, object], float]:
    authors = prior_replies.get("stage.0")
    if not authors or not all(isinstance(a, AutomatableAuthorReply) for a in authors):
        raise DocReviewError(f"Supply stage.0 dry_run_author replies to {role}")
    lint_repo = repo
    if repo is None:
        if scratch_root is None:
            raise DocReviewError("Supply repo or scratch_root for ticket lint")
        document = IsolatedInput(document_name, document_text.encode())
        lint_repo = scratch_root / f"ticket-lint-{uuid4().hex}"
        fs.mkdir(lint_repo)
    try:
        if repo is None:
            fs.write(lint_repo / document.rel_path, document.content)
        sets = []
        call_seq = 0
        for member_idx, author in enumerate(authors):
            results, pairs = _lint_set(author.tickets, lint_repo)
            oracles = defaultdict(Counter)
            for entry in author.oracle_ledger:
                oracles[entry.ticket_stem][entry.oracle] += 1
            records = []
            for draft, (ticket, findings) in zip(author.tickets, results, strict=True):
                clean = ticket is not None and not findings
                review = None
                if deep and clean:
                    call_seq += 1
                    # Capture slots must be flat stems and effect scopes lowercase alphanumerics.
                    slot = f"doc_review/{document_name}/m{member_idx}/{ticket.stem}"
                    scope = f"doc_review:{document_name}:m{member_idx}"
                    review = await requisition.review_ticket(
                        driver,
                        repo=lint_repo,
                        stem=ticket.stem,
                        text=draft.markdown,
                        specs_dir=specs_dir,
                        coverage_map=None,
                        tier=tier,
                        stem_slot="doc_review-" + hashlib.sha256(slot.encode()).hexdigest(),
                        run_seq=run_seq,
                        attempt=index + 1,
                        call_seq=call_seq,
                        expected_budget="surface",
                        prior=requisition.FIRST_REVIEW,
                        key_scope="docreview" + hashlib.sha256(scope.encode()).hexdigest(),
                    )
                records.append(
                    TicketLintRecord(
                        stem=draft.stem,
                        deliverable=draft.deliverable,
                        lint_clean=clean,
                        findings=findings,
                        oracle_counts=oracles[draft.stem],
                        review_verdict=review.verdict if review else None,
                        review_findings=review.findings if review else [],
                    )
                )
            sets.append(
                AuthorSetLintFacts(
                    tickets=records,
                    ticket_count=len(records),
                    lint_clean_count=sum(r.lint_clean for r in records),
                    oracle_counts=Counter(e.oracle for e in author.oracle_ledger),
                    human_gate_counts=Counter(e.gate_class for e in author.human_gate_ledger),
                    overlapping_pairs=pairs,
                    overlap_count=len(pairs),
                )
            )
    finally:
        if repo is None:
            fs.rmtree(lint_repo)
    facts = AutomatableMechanicalFacts(author_sets=sets, guide_sha256=guide_sha256, deliverable_coverage=_coverage(sets), automation_ratio=compute_automation_ratio(sets))
    return [IsolatedInput(f"stage-{index}/mechanical-facts.json", facts.model_dump_json().encode())], facts.model_dump(mode="json"), facts.automation_ratio
