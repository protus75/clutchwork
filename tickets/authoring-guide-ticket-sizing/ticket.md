---
state: confirmed
source: human
priority: P2
kind: chore
---

## Depends on
- none

## Context
- clutch/docs/host-authoring.md#What each section is for
- clutch/docs/host-authoring.md#Keeping tickets apart
- clutch/docs/host-authoring.md#Unit and integration tests
- tests/unit/test_host_authoring.py
- tests/integration/conftest.py

## Goal / Why
The shared ticket authoring guide `clutch/docs/host-authoring.md` gains a `## Ticket sizing` section, so every authoring surface (chat, the Author stage) aims for cohesive tickets of roughly 10-15 minutes of AI implementation time instead of 1-2 minute slices.

Why: tiny tickets (<=150 inserted lines) each pay the full Check and merge-regate overhead while using 11-15% of their attempt time on AI work (owner, 2026-12-14). The guide is the single source of authoring rules, and Author's prompt embeds it, so one edit reaches every surface.

## Boundary contract
### Host authoring guide
- disposition: extend
- owner: clutch/docs/host-authoring.md
- consumers: `clutch ticket new` (prints its path), the Author stage prompt (embeds it), chat sessions reading it, `clutch host docs`
- observable change: a new `## Ticket sizing` section placed after `## What each section is for` and before `## Keeping tickets apart`, with the owner's wording below
- compatibility: existing sections and the `Time budget` rule (split over 30m with a reason, always over 60m) are unchanged and consistent with it
- acceptance: criteria 1-2
- tests: `tests/unit/test_host_authoring.py`, `tests/integration/test_host_authoring_sizing.py`
- post-merge source of truth: clutch/docs/host-authoring.md

## Scope in / Scope out
Scope in:
- Add this section to `clutch/docs/host-authoring.md`, wording as the owner gave it, lightly formatted as one paragraph:

  `## Ticket sizing`: Aim for cohesive tickets that take roughly 10-15 minutes of actual AI implementation time (around 200-450 inserted lines for one cohesive change plus its tests), rather than slicing related work into 1-2 minute (<150-line) tickets that each pay the full Check and merge-regate overhead. Keep a ticket small only when the work is genuinely tiny on its own (a minimal bug fix, a single gate or config edit, or an independent foundation), and split only when bundling would cross unrelated subsystems or exceed one Implement session.
- In `tests/unit/test_host_authoring.py`, add only the two phrases of criterion 2 to the existing pinned tuple; add no new test function there.
- Create `tests/integration/test_host_authoring_sizing.py` with one test that reads the guide through a `Path(__file__)` anchor and asserts the heading order of criterion 1.
- Leave the doc's meta header alone; Check owns it.

Scope out:
- `CORE_TEMPLATE`, the agent rule files, prompt specs and the `Time budget` bullet are untouched; the Author spec embeds the guide, so it needs no edit (rule home: the guide alone, per the "One authoring process" rule).
- No lint or gate enforces sizing.

## Scope fence
- clutch/docs/host-authoring.md
- tests/unit/test_host_authoring.py
- tests/integration/test_host_authoring_sizing.py

## Acceptance criteria
1. `clutch/docs/host-authoring.md` has a `## Ticket sizing` heading between `## What each section is for` and `## Keeping tickets apart`, not elsewhere; checked by `tests/integration/test_host_authoring_sizing.py`.
2. The guide contains `slicing related work into 1-2 minute` and `split only when bundling would cross unrelated subsystems`; checked by `tests/unit/test_host_authoring.py`.
3. The guide's existing pinned phrases, lint-parity and docs-verb tests still pass; checked by `./dev.py test tests/integration/test_lint_guide_parity.py tests/unit/test_docs_verb.py`.

## Verification
```
./dev.py test tests/unit/test_host_authoring.py tests/integration/test_host_authoring_sizing.py tests/integration/test_lint_guide_parity.py tests/unit/test_docs_verb.py tests/unit/test_author.py
```

## Definition of rejected
- Any file outside the fence changes.
- A new test function is added to `tests/unit/test_host_authoring.py`.
- The sizing text contradicts the `Time budget` split thresholds.

## Time budget
- expected: 5m
- stuck: 10m