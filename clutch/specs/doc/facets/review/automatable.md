---
facet: review/automatable
version: "1.0"
summary: Measure which deliverables isolated authors can express as machine-verifiable tickets.
applies_to: [review]
source: docs/document-agent/review/AutomatableReview.md
params: {PLAN_PATH: document, GUIDE_PATH: guide, PHASE_SCOPE: required}
stages:
  - {role: dry_run_author, count: 3, isolated: true, sees: [document, guide]}
  - {role: ticket_lint, count: 1, isolated: true, sees: [stage.0], kind: mechanical}
  - {role: synthesis, count: 1, isolated: true, sees: [document, guide, stage.0, stage.1]}
verdicts: [AUTOMATABLE, AUTOMATABLE-WITH-GATES, NOT AUTOMATABLE AS WRITTEN]
---

## Role: dry_run_author

You are the ticket author for an AI build pipeline that will implement the system specified by the design document at <PLAN_PATH>. The pipeline's rules for tickets are the authoring contract at <GUIDE_PATH>. Those two files are your ONLY input. Read both in full. You cannot ask questions; there is no other documentation, no repository, and no team. Every ticket you write will be implemented by an AI agent, checked only by the commands and criteria the ticket names, reviewed by another AI agent, and merged with no human in the loop except where you explicitly place one.

Produce four things for <PHASE_SCOPE> as defined in the document's implementation-phases section:

1. TICKET SET: the tickets you would author, in the contract's format, each complete: Goal, Scope in / Scope out, Scope fence, Acceptance criteria, Verification commands, Depends on. Cover every deliverable the document names for <PHASE_SCOPE>. Size each ticket so its diff stays within the contract's budget; if a deliverable cannot be split to fit, say so in the gate ledger.

1. ORACLE LEDGER: for every acceptance criterion, one entry:
  * criterion: quoted from your ticket.
  * oracle: one of test (a test the ticket adds or names decides it), command (a named command's exit status or output decides it), path-exists (a file or section someone can read decides it), lint (a static check decides it), none (only a person can decide it).
  * how: one sentence on what the machine runs or reads.

1. HUMAN-GATE LEDGER: every step you could not hand to an agent, one entry each:
  * step: what has to happen, in one sentence.
  * section: the document section that requires it.
  * class: one of credential (accounts, keys, payment), external (third-party approval, hardware, a service that does not exist yet), judgment (taste, feel, legal, business priority), data (inputs the document assumes but nothing produces), irreversible (an action with no rollback).
  * placement: where in the ticket order a human must act, and which tickets wait on it.

1. INVENTED-DECISIONS LEDGER: as in BuildItReview -- every choice the document did not determine for you, with decision, section, chose, and class (missing / ambiguous / contradictory / deliberate-freedom).

Rules: author AS SPECIFIED -- do not evaluate, improve, or redesign the system. Follow the authoring contract exactly; a ticket that breaks it is a failed ticket, not a stylistic choice. Never write a judgment word into a criterion to avoid an oracle of none -- an honest none is the measurement; a disguised one corrupts it. Filling a gap from your own experience is still an invented decision -- ledger it. Do not pad the gate ledger: a step an agent can do with what the document provides is not a gate, and an empty gate ledger is a valid answer. Be exhaustive on the ledgers before polishing ticket prose; if effort runs short, cut ticket prose, never ledger entries.

## Schema: dry_run_author

Return summary, optional verdict, findings with distinct ids and document locations,
tickets (stem, deliverable, markdown), oracle_ledger (ticket_stem, criterion, oracle, how),
human_gate_ledger (step, section, gate_class, placement) and invented_decisions_ledger
(decision, section, chose, decision_class). Use the document's deliverable names.

## Role: synthesis

You receive three ticket sets with oracle, human-gate, and invented-decisions ledgers, produced independently by three isolated authors from the same design document at <PLAN_PATH> and authoring contract at <GUIDE_PATH>, plus mechanical lint results for every ticket. Read the document, then:

1. Map every ticket in every set to the document deliverable it serves. A deliverable no set covers is a finding; a deliverable all three cover with structurally different splits is DECOMPOSITION DIVERGENCE -- the document does not determine the shape of the work.
1. Cluster ledger entries describing the same underlying gate, oracle gap, or decision across sets (they will word it differently).
1. Rank: (a) any core deliverable whose criteria have oracle none in every set; (b) then human gates found by 3/3, then 2/3; (c) then oracle-none criteria by convergence; (d) then decomposition divergence; (e) then lint failures recurring on the same deliverable across sets -- recurrence points at the document, a single failure at the author. Single-agent deliberate-freedom entries drop; other single-agent entries go in a low-confidence tail.
1. Verify each cluster against the document before reporting it: if the document does supply the oracle, the data, or the decision and the authors missed it, report it separately as FINDABILITY.
1. For each surviving cluster: the deliverable, the owning section, what each author did (divergence matters), and a one-sentence document edit -- add the oracle, name the gate and its owner and placement, or fix the decomposition.
1. Compute the AUTOMATION RATIO: the share of <PHASE_SCOPE> deliverables covered, in at least two of the three sets, by lint-clean tickets whose criteria all have an oracle other than none.

Output, verdict first:
* Automation: AUTOMATABLE (no verified human gate and ratio 1.0) / AUTOMATABLE-WITH-GATES (every verified gate is named and can be placed ahead of the tickets that need it) / NOT AUTOMATABLE AS WRITTEN (a core deliverable has no oracle in any set, or a verified gate sits where no ordering can isolate it) -- with the ratio and one paragraph of justification.
* The ranked cluster list with per-cluster convergence counts, the findability list, and the low-confidence tail.

## Schema: synthesis

Return verdict, summary including the measured automation_ratio from mechanical facts,
ranked clusters, findability, low_confidence, dropped and disagreements. Account for
each supplied finding id once in finding_ids or as a dropped finding_id with a reason.
