## Outcome

premise_failed

## Surprises / judgment calls

Both final sequential verification commands passed with 326 unit tests passed, 2 integration tests passed and 382 integration tests skipped. Ruff lint and format checks passed. An additional targeted consumer run exposed three failures in two excluded unit files. Inspection identified further excluded integration tests that still expect lifted artifacts. Historical journal folding and historical prior-finding readers remain intact.

## Dead ends

The initial scan test expected no Git calls, but GitFake also records the main-write context, so the assertion was corrected to distinguish those calls from intake commits.

## Second problems filed

- box-001218-009a7ea1: docs/parallel-tickets-plan.md still describes lifting prior.diff to main.
- box-001219-494df235: docs/roadmap-driver-plan.md still describes lifting rework artifacts.
- box-001220-e9cfc5bf: docs/boundary-contract-plan.md still lists outbox lifting.
- box-001221-f70bd33c: docs/upstream-issue-plan.md still uses a file-intake example.
- box-001222-124288f8: Legacy retry evidence readers can lose prior findings when the worktree is removed because the retired lifts no longer preserve those artifacts on main.

## Resolved engine/model

- provider: codex
- model: gpt-6.3-astra
- spec: implement 2.30

## Predicted vs actual

none

