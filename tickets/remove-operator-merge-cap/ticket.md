---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- none

## Context
- tests/integration/test_ask_plan_handoff.py
- docs/how-clutch-works.md#2.1 Verbs

## On-demand
- clutch/specs/ask/plan-ticket-serve.md
- clutch/specs/ask/plan-ticket-drain.md

## Goal / Why
Remove the 20-merged-ticket session handoff cap from the shipped unattended operator kickoff prompts (`clutch/specs/ask/plan-ticket-serve.md` and `clutch/specs/ask/plan-ticket-drain.md`), their verb table descriptions in `docs/how-clutch-works.md`, and the integration tests in `tests/integration/test_ask_plan_handoff.py`. The owner explicitly directed removing this cap so unattended `plan-ticket-serve` and `plan-ticket-drain` sessions run continuously until their stop condition holds or the owner stops them, rather than halting after 20 merges for a manual session handoff.

## Boundary contract
### Operator kickoff prompts
- disposition: extend
- owner: clutch/specs/ask/plan-ticket-serve.md, clutch/specs/ask/plan-ticket-drain.md
- consumers: clutch/ask.py, operator agents running `clutch prompt plan-ticket-serve` or `clutch prompt plan-ticket-drain`, tests/integration/test_ask_plan_handoff.py
- observable change: remove the automatic stop-and-handoff-after-20-merged-tickets cap and handoff-report paste line from both rendered kickoff prompts while preserving the operator log, optional reading of an existing `HANDOFF` section at startup, live-state rules, and `Still open:` reply list
- compatibility: `clutch prompt plan-ticket-serve` and `clutch prompt plan-ticket-drain` keep their CLI and MCP interfaces, template variables, and all other supervision rules; `tests/integration/test_ask_plan_handoff.py` updates its assertions for the removed cap
- acceptance: rendered prompts omit any 20-merged-ticket stop/handoff cap, state that the session runs continuously until the stop condition holds or the owner stops it, preserve the operator log and `Still open:` rules, and match each other on shared session rules
- tests: `tests/integration/test_ask_plan_handoff.py`
- post-merge source of truth: clutch/specs/ask/plan-ticket-serve.md, clutch/specs/ask/plan-ticket-drain.md

## Scope in / Scope out
Scope in:
- `clutch/specs/ask/plan-ticket-serve.md`: in the `Supervising:` bullet starting `- Keep a log the next tick reads`, remove the automatic stop/handoff after 20 merged tickets (`After 20 merged tickets since this session began, counted from \`clutch view status\`, never wall-clock time, finish the current tick, write a HANDOFF section at the end of the log, report, and stop.`) and the handoff-report paste line (`End the handoff report with the one line the owner pastes into a new session: ...`). Keep the operator log rule (`Keep a log the next tick reads, recording every action, verdict, and filing.`), optional startup read of an existing `HANDOFF` section (`Before the before-start checks finish, read the HANDOFF section at the end of the log if present, then read the live queue.`), the rule that any `HANDOFF` section holds only decisions/open threads/verdicts/owner chat instructions and never copies ticket stems, statuses, order, or engine state (reading live state from `clutch view snapshot` and `clutch view status`), and `End each reply with a Still open: list.` State explicitly that there is no merged-ticket count cap and the session runs continuously until the stop condition holds or the owner stops it.
- `clutch/specs/ask/plan-ticket-drain.md`: apply the identical edit to its `Supervising:` bullet starting `- Keep a log the next tick reads`, so both kickoff prompts remain identical on shared session rules.
- `docs/how-clutch-works.md`: in section `2.1 Verbs`, remove `, stopping for a handoff after 20 merged tickets` from the `prompt plan-ticket-serve` and `prompt plan-ticket-drain` rows while leaving the rest of both rows and the rest of the document unchanged.
- `tests/integration/test_ask_plan_handoff.py`: update `test_session_handoff` and `test_shared_session_rules_match` (and the `# purpose:` header comment if needed) so that:
  - for both `plan-ticket-drain` and `plan-ticket-serve`, the test asserts that `20 merged tickets`, `write a HANDOFF section at the end of the log, report, and stop`, and `End the handoff report` are NOT present in the rendered prompt;
  - for both prompts, the test still asserts the operator log rule, reading an existing `HANDOFF` section if present, never copying queue/engine state into a handoff, running continuously without a merged-ticket cap, `Still open:`, the `clutch view events` monitor rules, and the once-per-release phase closure rules;
  - `test_shared_session_rules_match` still asserts that the `- Keep a log the next tick reads`, `- Once the queue has drained`, and `clutch view events` rules match between `plan-ticket-drain` and `plan-ticket-serve`;
  - add an assertion reading `docs/how-clutch-works.md` via `Path(__file__).resolve().parents[2]` confirming both `| \`prompt plan-ticket-serve\` |` and `| \`prompt plan-ticket-drain\` |` rows exist and neither mentions `20 merged tickets`.

Scope out:
- Do not modify `clutch/ask.py` or any other prompt spec, host guide, or test file outside the fence.
- Do not modify engine self-upgrade handoffs (`drain_handoff` / `serve_handoff`) or worker stage handoffs.
- Do not add tests to any hot test file.

## Scope fence
- clutch/specs/ask/plan-ticket-serve.md
- clutch/specs/ask/plan-ticket-drain.md
- docs/how-clutch-works.md
- tests/integration/test_ask_plan_handoff.py

## Acceptance criteria
1. `./dev.py test tests/integration/test_ask_plan_handoff.py` exits 0 and asserts for both `plan-ticket-serve` and `plan-ticket-drain` that `20 merged tickets`, `write a HANDOFF section at the end of the log, report, and stop`, and `End the handoff report` are absent (ruling out leaving the 20-merge stop cap in either prompt), while the operator log, optional startup `HANDOFF` read, live-state handoff rule, continuous-run rule, `Still open:` list, `clutch view events` monitor rules, and once-per-release phase closure rules are present and match between both prompts.
2. `./dev.py test tests/integration/test_ask_plan_handoff.py` asserts that `docs/how-clutch-works.md` contains the `| \`prompt plan-ticket-serve\` |` and `| \`prompt plan-ticket-drain\` |` rows and neither row contains `20 merged tickets` (ruling out stale doc text claiming a 20-merge handoff cap).
3. `./dev.py test tests/integration/test_ask_mcp_supervision.py` exits 0, ruling out regressions in MCP-first supervision, event waiting, subagent routing, or serve-lifecycle assertions for `plan-ticket-serve` and `plan-ticket-drain`.

## Verification
```
./dev.py test tests/integration/test_ask_plan_handoff.py tests/integration/test_ask_mcp_supervision.py
```

## Definition of rejected
- Either `clutch/specs/ask/plan-ticket-serve.md` or `clutch/specs/ask/plan-ticket-drain.md` still instructs the operator to stop or write a handoff after 20 merged tickets.
- The operator log rule, optional startup `HANDOFF` read, `Still open:` list, events-monitor rule, or once-per-release phase closure rule is dropped or diverges between `plan-ticket-serve.md` and `plan-ticket-drain.md`.
- Any file outside `## Scope fence` is modified, or any test is added to a hot test file.

## Time budget
- expected: 5m
- stuck: 10m
