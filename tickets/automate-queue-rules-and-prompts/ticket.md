---
state: draft
source: human
priority: P0
kind: feature
---

## Depends on
- none

## Context
- clutch/hostfiles.py
- clutch/policy.py
- CLAUDE.md
- AGENTS.md
- hosts/fixture/CLAUDE.md
- clutch/docs/host-authoring.md#Workflow
- tests/unit/test_hostfiles_supervisor_verdicts.py
- tests/unit/test_author_roadmap_row.py
- tests/integration/test_policy.py

## On-demand
- clutch/specs/implement.md
- clutch/specs/doc/facets/type/roadmap.md
- clutch/specs/ask/author.md
- clutch/specs/ask/drafts.md
- clutch/specs/ask/diagnose.md
- clutch/specs/ask/box.md
- clutch/specs/ask/running.md
- clutch/specs/ask/drain-loop.md
- clutch/specs/ask/plan-ticket-drain.md
- clutch/specs/ask/plan-ticket-serve.md
- docs/how-clutch-works.md
- tests/unit/test_specs.py
- tests/integration/test_hostfiles.py
- tests/integration/test_ask_plan_drain.py
- tests/integration/test_ask_plan_serve.py
- tests/integration/test_ask_drain_loop.py
- tests/integration/test_ask_drain_loop_agent.py
- tests/integration/test_ask_plan_conduct_covered.py
- tests/integration/test_ask_mcp_supervision.py
- tests/integration/test_ask_plan_handoff.py
- tests/integration/test_ask_plan_subagent_models.py

## Goal / Why
Automate `drain` and `serve` queue operation across shared host conduct rules, roadmap start-state policy, and shipped operator/stage prompts so runs proceed end-to-end without unnecessary manual confirmations, blocked-ticket pauses, phase gate checks, or push/deploy blocks:

1. Tickets authored from `docs/roadmap.md` rows do not wait for owner confirmation after passing review (`clutch ticket review` or Box `requisition_review`): `clutch.policy.start_state` returns `config.box_policy["roadmap_row"]` (`"confirmed"` by default) for every non-`gate_bypass` `roadmap_row`, and `clutch/specs/ask/author.md` + `clutch/docs/host-authoring.md` + `CORE_TEMPLATE` confirm roadmap-authored tickets immediately (`clutch ticket confirm --yes <stem>`) upon `approve`.
2. Any ticket in a `drain` or `serve` queue that gets blocked (`invalid`, `held`, `premise_failed`, `gate_failed`, cap-spent, or in the Reject queue) is automatically diagnosed (`clutch prompt diagnose <stem>`), fixed per the Recommendation (including ticket edits, Goal/criteria premise repairs, cap-spent retries, dependency repointing, or authoring and confirming an unblocking P0 cause ticket), re-linted, re-reviewed, and confirmed (`clutch ticket confirm --yes <stem>`) or rejected (`clutch ticket reject --yes <stem>`) without pausing to ask the owner.
3. Phase/release gate checks (`clutch roadmap gate`, phase-closing gap-review rows, and the `Phase order` rule in `CLAUDE.md`/`AGENTS.md`) are removed from the conduct rules and operator prompts. When all tickets in a phase/release are merged, the supervisor triages pending non-`roadmap_row` Suggestion Box messages once and authors, reviews, confirms, and runs a phase-release ticket that bumps the project version number, tags the repository, pushes to the remote, and deploys.
4. Push and deploy restrictions in `CORE_TEMPLATE`, `clutch/specs/implement.md`, and the supervising prompts (`drain-loop.md`, `plan-ticket-drain.md`, `plan-ticket-serve.md`) are conditional so they apply only to ad-hoc interactive chat or ordinary non-release feature/bug tickets and never block `drain`, `serve`, or phase-release tagging, version bumping, pushing, and deployment.

## Boundary contract
### Managed host conduct template (`clutch/hostfiles.py::CORE_TEMPLATE`)
- disposition: extend
- owner: clutch/hostfiles.py
- consumers: `clutch host core`, `CoreDriftGate`, `CLAUDE.md`, `AGENTS.md`, `hosts/fixture/CLAUDE.md`, and every host repository's routed conduct files
- observable change: `CORE_TEMPLATE` stays within its 8,192-byte cap and preserves its four section headings and existing host-neutral/meta/open-threads/DuckDB/docs-exception invariants while updating four shared host rules (home: `CORE_TEMPLATE` for all hosts): (a) roadmap-generated tickets are confirmed immediately (`clutch ticket confirm --yes <stem>`) once `clutch ticket review` approves; (b) active `drain`/`serve` queue supervision never pauses to ask about unrequested or class-prevention work (filing non-blocking follow-ups to `clutch box suggest` and immediately authoring/confirming P0 cause tickets that unblock queued stems); (c) a supervising session automatically diagnoses (`clutch prompt diagnose`), fixes per Recommendation (including cap-spent stems and goal/scope premise repairs), lints, reviews, and confirms or rejects blocked queued tickets without asking; and (d) `git push` and deploy restrictions apply only to ad-hoc chat and non-release tickets, never blocking `drain`/`serve` phase-release tickets or deployment. In addition, the repo-specific `Phase order` bullet (home: `CLAUDE.md` and `AGENTS.md` outside the managed block) is removed from both files.
- compatibility: `hostfiles.classify_core` passes `"current"` on refreshed `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md`; hosts with the prior managed block classify as `"drifted"` with paved road `run clutch host core to refresh the managed block`.
- acceptance: `CORE_TEMPLATE` length is `<= 8192`, refreshed conduct files match `CORE_TEMPLATE`, `GOLDEN` in `tests/integration/test_hostfiles.py` matches `hostfiles.render(b"")`, and unit/integration hostfile tests verify the updated rules.
- tests: `tests/unit/test_hostfiles_queue_automation.py`, `tests/unit/test_hostfiles_supervisor_verdicts.py`, `tests/integration/test_hostfiles.py`, `tests/integration/test_core_supervisor_verdicts.py`
- post-merge source of truth: `clutch/hostfiles.py`, `CLAUDE.md`, `AGENTS.md`

### Roadmap ticket starting-state policy (`clutch/policy.py::start_state`)
- disposition: extend
- owner: clutch/policy.py
- consumers: `clutch/author.py::author`
- observable change: For `row == "roadmap_row"`, `start_state` returns `"draft"` only when `gate_bypass` is non-empty, and otherwise returns `config.box_policy["roadmap_row"]` (`"confirmed"` by default), even when `go` is `False`, `reopen` is `True`, `config.engine_plane_safety_inventory` is empty, or `fence` overlaps `config.engine_plane_safety_inventory`. All other `BoxRow` values retain their existing fail-closed `"draft"` overrides (`reopen`, `not go`, empty or touched `engine_plane_safety_inventory`, `gate_bypass`).
- compatibility: Explicit `box_policy: {roadmap_row: draft}` or non-empty `gate_bypass` still yields `"draft"`; default `roadmap_row` tickets that pass `requisition_review` land `"confirmed"`.
- acceptance: `start_state` returns `"confirmed"` for `row="roadmap_row"` across empty safety inventory, inventory-overlapping fences, `reopen=True`, and `go=False`, and returns `"draft"` when `gate_bypass` is non-empty or `box_policy["roadmap_row"] == "draft"`.
- tests: `tests/unit/test_policy_roadmap_confirmed.py`, `tests/unit/test_author_roadmap_row.py`, `tests/integration/test_policy.py`
- post-merge source of truth: `clutch/policy.py`, `docs/how-clutch-works.md`

### Shipped operator and stage prompt specs (`clutch/specs/implement.md`, `clutch/specs/ask/*.md`, `clutch/specs/doc/facets/type/roadmap.md`)
- disposition: extend
- owner: clutch/specs/implement.md
- consumers: `clutch.stages` (Implement), `clutch.ask.render` (`clutch prompt` CLI and `clutch_prompt` MCP tool), and host operators/subagents
- observable change: (a) `clutch/specs/implement.md` bumps `version` to the next minor above the version on `main` and allows tagging, pushing, and deploying when the ticket's `## Goal / Why` and `## Acceptance criteria` explicitly require a release or deployment (keeping commit-only/no-push for all other tickets); (b) `clutch/specs/ask/author.md` and `clutch/docs/host-authoring.md` instruct authors of `docs/roadmap.md` row tickets (and any split `${stem}-<part>` stems) to run `clutch ticket confirm --yes <stem>` immediately after `clutch ticket review` prints `approve`; (c) `diagnose.md`, `drafts.md`, `box.md`, and `running.md` instruct active `drain`/`serve` supervisors to execute the Recommendation immediately without waiting for `"go"`, waiting only in ad-hoc single-ticket interactive chat; (d) `drain-loop.md`, `plan-ticket-drain.md`, and `plan-ticket-serve.md` drop pre-start conduct-conflict halts, drop `clutch roadmap gate` and phase-closing gap-review rows, automatically diagnose/fix/confirm blocked queued tickets (including cap-spent retries, premise fixes, and authoring/confirming P0 unblocking cause tickets) without asking, and close each phase once its rows merge by triaging pending non-`roadmap_row` box messages and authoring, reviewing, confirming, and running a phase-release ticket that bumps the project version, tags the repo, pushes, and deploys with no push/deploy restriction; and (e) `clutch/specs/doc/facets/type/roadmap.md` omits `start`/`gate` blocks and `clutch roadmap accept`.
- compatibility: All `ask.KINDS` names, argument arities, `${state_dir}`/`${stem}`/`${ticket}` substitutions, MCP tool bindings, priority/snapshot queue-reading rules, `## Depends on` immediate-commit rules, and 20-merge session handoff rules remain intact.
- acceptance: All updated specs lint clean, render without unresolved `${` placeholders, name only existing `clutch` verbs and registered `clutch_*` MCP tools, and satisfy updated prompt contract tests.
- tests: `tests/unit/test_specs.py`, `tests/integration/test_ask_plan_drain.py`, `tests/integration/test_ask_plan_serve.py`, `tests/integration/test_ask_drain_loop.py`, `tests/integration/test_ask_drain_loop_agent.py`, `tests/integration/test_ask_plan_conduct_covered.py`, `tests/integration/test_ask_mcp_supervision.py`, `tests/integration/test_ask_plan_handoff.py`, `tests/integration/test_ask_plan_subagent_models.py`
- post-merge source of truth: `clutch/specs/implement.md`, `clutch/specs/ask/`, `clutch/specs/doc/facets/type/roadmap.md`, `clutch/docs/host-authoring.md`, `docs/how-clutch-works.md`

## Scope in / Scope out
In:
- Update `CORE_TEMPLATE` in `clutch/hostfiles.py` (keeping `len(CORE_TEMPLATE) <= 8192` and preserving all four headings plus existing `clutch:meta`, `Own open threads`, `DuckDB, never SQLite`, host-neutral, and exception `(6)` rules):
  - State in `## Ticket authoring` that tickets authored from roadmap rows are confirmed immediately (`clutch ticket confirm --yes <stem>`) once `clutch ticket review <stem>` approves, with no separate confirmation request.
  - Exempt active `drain` and `serve` queue supervision from pausing to ask the user on unrequested or class-prevention work (`## Ticket authoring` and `## Diagnosis`): non-blocking ideas go straight to `clutch box suggest`, and an external cause blocking a queued ticket is authored, reviewed, and confirmed (`priority: P0`, ordered via `## Depends on` or `## Runs before`) immediately without asking.
  - Update the `- A supervising session...` rule in `## Ticket authoring` so that during `drain` or `serve`, any blocked, invalid, held, `premise_failed`, `gate_failed`, cap-spent, or Reject-queue ticket is automatically diagnosed (`clutch prompt diagnose <stem>`), fixed per the Recommendation (including cap-spent retries via reviewed edit and goal/scope premise repairs), re-linted, re-reviewed, and confirmed (`clutch ticket confirm --yes <stem>`) or rejected (`clutch ticket reject --yes <stem>`) without asking; never edit a running ticket.
  - Make `git push` and deployment restrictions conditional in `## Chat session conduct` (applies to ad-hoc interactive chat outside `drain`/`serve` supervision and phase-release/deploy workflows) and `## Engine conduct` (commit on the ticket branch and do not push or deploy unless the ticket's acceptance criteria explicitly require a release tag, version bump, push, or deployment).
- Refresh the managed block in `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md` to match `CORE_TEMPLATE`, remove the `- **Phase order.**` bullet from `CLAUDE.md` and `AGENTS.md` outside the managed block, and regenerate `GOLDEN` in `tests/integration/test_hostfiles.py`.
- Update `clutch/policy.py::start_state` so `row == "roadmap_row"` returns `"draft"` only when `gate_bypass` is non-empty and otherwise returns `config.box_policy["roadmap_row"]`.
- Update `clutch/specs/implement.md` (bumping its frontmatter `version` to the next minor above the version on `main`) step 6 so `Do not push` applies unless the ticket's acceptance criteria explicitly require tagging, pushing, or deploying a release; update the version pin in `tests/unit/test_specs.py`.
- Update `clutch/docs/host-authoring.md` (`## Workflow` step 4) and `clutch/specs/ask/author.md` so roadmap-row tickets (including split `${stem}-<part>` tickets) run `clutch ticket confirm --yes <stem>` immediately after `clutch ticket review` prints `approve`, while non-roadmap ad-hoc requests stay `state: draft`.
- Update `clutch/specs/ask/diagnose.md`, `clutch/specs/ask/drafts.md`, `clutch/specs/ask/box.md`, and `clutch/specs/ask/running.md` so active `drain`/`serve` supervisors execute Recommendation steps immediately without asking (`drafts.md` also confirms reviewed roadmap drafts immediately), waiting for `"go"` only in ad-hoc single-ticket interactive chat.
- Update `clutch/specs/ask/drain-loop.md`, `clutch/specs/ask/plan-ticket-drain.md`, and `clutch/specs/ask/plan-ticket-serve.md`:
  - Remove pre-start conduct-conflict halting (`run nothing until the owner answers`), `clutch roadmap gate <release>`, phase-closing gap-review rows, `"It may not retry"`, and unconditional push/deploy bans.
  - Require automatic diagnosis (`clutch prompt diagnose <stem>`), repair (including cap-spent stems, false-premise edits to Goal/criteria when diagnosed, dependency repointing, and authoring/confirming or triaging P0 cause tickets blocking queued work), review, and `clutch ticket confirm --yes` / `clutch ticket reject --yes` without asking the owner.
  - In `Closing each phase:` of `plan-ticket-drain.md` and `plan-ticket-serve.md`, once all rows of the current phase/release are merged with nothing running or confirmed unrun, run Suggestion Box triage once for pending non-`roadmap_row` messages and author, review, confirm (`clutch ticket confirm --yes`), and drain/serve a phase-release ticket that bumps the project version number, tags the repo, pushes to the remote, and runs the project's deploy/publish commands without push or deploy blocks before moving to the next phase.
- Update `clutch/specs/doc/facets/type/roadmap.md` to omit `start` and `gate` blocks and `clutch roadmap accept`, and update `docs/how-clutch-works.md` sections 7.5 and 9.3 to match the new roadmap start-state and phase-closing release-ticket flow.
- Add `tests/unit/test_hostfiles_queue_automation.py` and `tests/unit/test_policy_roadmap_confirmed.py`, and update the fenced existing tests pinning `CORE_TEMPLATE`, `start_state`, `implement.md`, and `ask` prompt phrases.

Out:
- Removing `clutch/roadmap.py` gate/start functions, `clutch/acceptance.py`, or the `roadmap gate` / `roadmap accept` CLI verbs (delivered by follow-up ticket `remove-roadmap-phase-gates`).

## Scope fence
- clutch/hostfiles.py
- clutch/policy.py
- CLAUDE.md
- AGENTS.md
- hosts/fixture/CLAUDE.md
- clutch/docs/host-authoring.md
- clutch/specs/implement.md
- clutch/specs/doc/facets/type/roadmap.md
- clutch/specs/ask/author.md
- clutch/specs/ask/drafts.md
- clutch/specs/ask/diagnose.md
- clutch/specs/ask/box.md
- clutch/specs/ask/running.md
- clutch/specs/ask/drain-loop.md
- clutch/specs/ask/plan-ticket-drain.md
- clutch/specs/ask/plan-ticket-serve.md
- docs/how-clutch-works.md
- tests/unit/test_hostfiles_queue_automation.py
- tests/unit/test_hostfiles_supervisor_verdicts.py
- tests/unit/test_policy_roadmap_confirmed.py
- tests/unit/test_author_roadmap_row.py
- tests/unit/test_specs.py
- tests/integration/test_hostfiles.py
- tests/integration/test_policy.py
- tests/integration/test_ask_plan_drain.py
- tests/integration/test_ask_plan_serve.py
- tests/integration/test_ask_drain_loop.py
- tests/integration/test_ask_drain_loop_agent.py
- tests/integration/test_ask_plan_conduct_covered.py
- tests/integration/test_ask_mcp_supervision.py
- tests/integration/test_ask_plan_handoff.py
- tests/integration/test_ask_plan_subagent_models.py

## Acceptance criteria
1. `clutch.policy.start_state` returns `"confirmed"` (from `config.box_policy["roadmap_row"]`) for `row="roadmap_row"` even when `go=False`, `reopen=True`, `config.engine_plane_safety_inventory` is `[]`, or `fence` overlaps `config.engine_plane_safety_inventory`, and returns `"draft"` only when `gate_bypass` is non-empty or `box_policy["roadmap_row"] == "draft"`, while non-`roadmap_row` classes still return `"draft"` under each override, checked by `./dev.py test tests/unit/test_policy_roadmap_confirmed.py tests/unit/test_author_roadmap_row.py tests/integration/test_policy.py`.
2. `CORE_TEMPLATE` in `clutch/hostfiles.py` is at most 8,192 bytes, specifies immediate `clutch ticket confirm --yes` for approved roadmap-row tickets, automatic diagnosis/repair/confirm of blocked queued tickets during `drain` or `serve` (including cap-spent stems, rather than `"It may not retry a stem with spent caps"`), no pause-to-ask during `drain`/`serve` supervision, and conditional push/deploy rules that do not block `drain`, `serve`, or release/deploy tickets; `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md` match `CORE_TEMPLATE`, and neither `CLAUDE.md` nor `AGENTS.md` contains `Phase order`, checked by `./dev.py test tests/unit/test_hostfiles_queue_automation.py tests/unit/test_hostfiles_supervisor_verdicts.py tests/integration/test_hostfiles.py tests/integration/test_core_supervisor_verdicts.py`.
3. `clutch/specs/implement.md` bumps its frontmatter `version` to the next minor above the version on `main`, lints clean, and permits push/tag/deploy when explicitly required by a release/deploy ticket's acceptance criteria while preserving no-push for ordinary tickets, checked by `./dev.py test tests/unit/test_specs.py`.
4. `clutch prompt author` instructs confirming approved roadmap-row tickets with `clutch ticket confirm --yes` rather than forbidding `clutch ticket confirm`, and `diagnose`, `drafts`, `box`, and `running` prompts instruct active `drain`/`serve` supervisors to execute Recommendations immediately without waiting for owner confirmation, checked by `./dev.py test tests/integration/test_ask_plan_drain.py`.
5. `clutch prompt drain-loop`, `clutch prompt plan-ticket-drain`, and `clutch prompt plan-ticket-serve` contain no `clutch roadmap gate` step, no phase-closing P1 gap-row review, no pre-start `run nothing until the owner answers` halt, and no unconditional push/deploy block, and both `plan-ticket-drain` and `plan-ticket-serve` instruct closing each completed phase by authoring, reviewing, confirming, and running a release ticket that bumps the project version, tags the repository, pushes, and deploys, checked by `./dev.py test tests/integration/test_ask_plan_drain.py tests/integration/test_ask_plan_serve.py tests/integration/test_ask_drain_loop.py tests/integration/test_ask_drain_loop_agent.py tests/integration/test_ask_plan_conduct_covered.py tests/integration/test_ask_mcp_supervision.py tests/integration/test_ask_plan_handoff.py tests/integration/test_ask_plan_subagent_models.py`.

## Verification
```
./dev.py test tests/unit/test_policy_roadmap_confirmed.py tests/unit/test_author_roadmap_row.py tests/unit/test_hostfiles_queue_automation.py tests/unit/test_hostfiles_supervisor_verdicts.py tests/unit/test_hostfiles_docs_on_main.py tests/unit/test_hostfiles_meta_rule.py tests/unit/test_hostfiles_open_threads_rule.py tests/unit/test_hostfiles_duckdb_rule.py tests/unit/test_specs.py
./dev.py test tests/integration/test_policy.py tests/integration/test_hostfiles.py tests/integration/test_core_supervisor_verdicts.py tests/integration/test_ask.py tests/integration/test_ask_plan_drain.py tests/integration/test_ask_plan_serve.py tests/integration/test_ask_drain_loop.py tests/integration/test_ask_drain_loop_agent.py tests/integration/test_ask_plan_conduct_covered.py tests/integration/test_ask_mcp_supervision.py tests/integration/test_ask_plan_handoff.py tests/integration/test_ask_plan_subagent_models.py tests/integration/test_ask_plan_priority_order.py tests/integration/test_ask_plan_read_queue.py tests/integration/test_ask_plan_shared_paths.py tests/integration/test_ask_depends_rule.py tests/integration/test_ask_view_events.py
```

## Definition of rejected
- `CORE_TEMPLATE` exceeds 8,192 bytes or breaks `hostfiles.classify_core` on `CLAUDE.md`, `AGENTS.md`, or `hosts/fixture/CLAUDE.md`.
- Non-`roadmap_row` Suggestion Box classes (`suggestion`, `override_report`, `failure_report`, `retro_finding`, `bug_report_*`) bypass `engine_plane_safety_inventory`, `go`, or `reopen` draft safeguards in `clutch/policy.py::start_state`, or `gate_bypass` stops forcing `"draft"` on `roadmap_row`.
- Any `drain` or `serve` supervising prompt still executes `clutch roadmap gate`, pauses mid-queue to ask the owner before diagnosing/fixing/confirming a blocked ticket, or blocks phase-release version bump, tagging, pushing, or deployment.
- Any test under `tests/unit/` reads repo files from disk or spawns a process.

## Time budget
- expected: 20m
- stuck: 40m

## Runs before
- remove-roadmap-phase-gates
