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
- tests/unit/test_hostfiles_docs_on_main.py
- tests/unit/test_hostfiles_meta_rule.py
- tests/unit/test_hostfiles_open_threads_rule.py
- tests/unit/test_hostfiles_duckdb_rule.py
- tests/unit/test_author_roadmap_row.py
- tests/integration/test_policy.py
- tests/integration/test_core_supervisor_verdicts.py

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
Automate `drain` and `serve` queue operation across shared host conduct rules, roadmap start-state policy, and shipped operator/stage prompts so runs proceed end-to-end without manual confirmations on roadmap tickets, blocked-ticket pauses, phase gate checks, or push/deploy blocks:

1. Roadmap-generated tickets do not wait for owner confirmation after passing review across both roadmap authoring channels:
   - In the engine's Box `roadmap_row` channel (`clutch roadmap author` -> `clutch.author.author` -> `clutch.policy.start_state`), `start_state` returns `config.box_policy["roadmap_row"]` (`"confirmed"` by default) for every non-`gate_bypass` `roadmap_row`. Roadmap rows are owner-planned work in the repository's roadmap and still pass `requisition_review`, mechanical Check gates, and `review`, so empty or overlapping `engine_plane_safety_inventory` and `reopen` no longer demote them to `"draft"`; `gate_bypass` and explicit `box_policy: {roadmap_row: draft}` still force `"draft"`.
   - In the subagent hand-authoring channel (`clutch prompt author <stem>`, which runs `clutch ticket new` -> `lint` -> `review`), `clutch/specs/ask/author.md`, `clutch/docs/host-authoring.md`, and `CORE_TEMPLATE` instruct running `clutch ticket confirm --yes <stem>` immediately upon `approve` for roadmap-row stems (and any split `${stem}-<part>` stems). These two paths cover disjoint authoring channels rather than duplicating each other.
2. Any ticket in a `drain` or `serve` queue that gets blocked (`invalid`, `held`, `premise_failed`, `gate_failed`, cap-spent, or in the Reject queue) is automatically diagnosed (`clutch prompt diagnose <stem>`), fixed per the Recommendation (including ticket edits, Goal/criteria premise repairs, cap-spent retries via reviewed edit, dependency repointing, or authoring and confirming an unblocking P0 cause ticket), re-linted, re-reviewed, and confirmed (`clutch ticket confirm --yes <stem>`) or rejected (`clutch ticket reject --yes <stem>`) without pausing to ask the owner.
3. Phase/release gate checks (`clutch roadmap gate`, phase-closing gap-review rows, and the `Phase order` rule in `CLAUDE.md`/`AGENTS.md`) are removed from the conduct rules and operator prompts. When all tickets in a phase/release are merged, the supervisor triages pending non-`roadmap_row` Suggestion Box messages once and authors, lints, reviews, confirms (`clutch ticket confirm --yes`), and runs a phase-release ticket per project at that time (for example `release-<version>`) that bumps the project version number, tags the repository, pushes to the remote, and deploys.
4. Push and deploy restrictions in `CORE_TEMPLATE`, `clutch/specs/implement.md`, and the supervising prompts (`drain-loop.md`, `plan-ticket-drain.md`, `plan-ticket-serve.md`) are conditional so they apply only to ad-hoc interactive chat or ordinary non-release tickets and never block `drain`, `serve`, or phase-release tagging, version bumping, pushing, and deployment.

## Boundary contract
### Managed host conduct template (`clutch/hostfiles.py::CORE_TEMPLATE`)
- disposition: extend
- owner: clutch/hostfiles.py
- consumers: `clutch host core`, `CoreDriftGate`, `CLAUDE.md`, `AGENTS.md`, `hosts/fixture/CLAUDE.md`, and every host repository's routed conduct files
- observable change: `CORE_TEMPLATE` (currently 8,088 bytes out of its 8,192-byte cap; 104 bytes of headroom before edits) compresses verbose prose in its existing `Never write a ticket from memory`, unrequested-work, diagnosis-prevention, supervising-session, chat-push, and engine-commit bullets so total length remains `<= 8192` bytes while preserving all four headings and existing host-neutral/meta/open-threads/DuckDB/docs-exception invariants, and updates four shared host rules (home: `CORE_TEMPLATE` for all hosts): (a) roadmap-generated tickets are confirmed immediately (`clutch ticket confirm --yes <stem>`) once `clutch ticket review` approves; (b) active `drain`/`serve` queue supervision skips pausing to ask about unrequested or class-prevention work (filing non-blocking follow-ups to `clutch box suggest` and immediately authoring/confirming P0 cause tickets that unblock queued stems); (c) a supervising session automatically diagnoses (`clutch prompt diagnose`), fixes per Recommendation (including cap-spent stems and goal/scope premise repairs), lints, reviews, and confirms or rejects blocked queued tickets without asking; and (d) `git push` and deploy restrictions apply only to ad-hoc chat and non-release tickets, never blocking `drain`/`serve` phase-release tickets or deployment. In addition, the repo-specific `Phase order` bullet (home: `CLAUDE.md` and `AGENTS.md` outside the managed block) is removed from both files.
- compatibility: `hostfiles.classify_core` passes `"current"` on refreshed `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md`; hosts with the prior managed block classify as `"drifted"` with paved road `run clutch host core to refresh the managed block`.
- acceptance: `len(CORE_TEMPLATE) <= 8192`, refreshed conduct files match `CORE_TEMPLATE`, `GOLDEN` in `tests/integration/test_hostfiles.py` matches `hostfiles.render(b"")`, neither `CLAUDE.md` nor `AGENTS.md` contains `Phase order`, and unit/integration hostfile tests pass.
- tests: `tests/unit/test_hostfiles_queue_automation.py`, `tests/unit/test_hostfiles_supervisor_verdicts.py`, `tests/unit/test_hostfiles_docs_on_main.py`, `tests/unit/test_hostfiles_meta_rule.py`, `tests/unit/test_hostfiles_open_threads_rule.py`, `tests/unit/test_hostfiles_duckdb_rule.py`, `tests/integration/test_hostfiles.py`, `tests/integration/test_core_supervisor_verdicts.py`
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
- observable change: (a) `clutch/specs/implement.md` bumps its frontmatter `version` from `"2.29"` (read from `clutch/specs/implement.md` on `main`) to the next minor version (`"2.30"`) and allows tagging, pushing, and deploying when the ticket's `## Goal / Why` and `## Acceptance criteria` explicitly require a release or deployment (keeping commit-only/no-push for all other tickets); (b) `clutch/specs/ask/author.md` and `clutch/docs/host-authoring.md` instruct authors of roadmap-row tickets (and any split `${stem}-<part>` stems) to run `clutch ticket confirm --yes <stem>` immediately after `clutch ticket review` prints `approve`, and `host-authoring.md` step 4 instructs non-roadmap human authors to run `clutch ticket confirm <stem>` directly after review approves; (c) `diagnose.md`, `drafts.md`, `box.md`, and `running.md` instruct active `drain`/`serve` supervisors to execute the Recommendation immediately without waiting for `"go"`, waiting only in ad-hoc single-ticket interactive chat; (d) `drain-loop.md`, `plan-ticket-drain.md`, and `plan-ticket-serve.md` drop pre-start conduct-conflict halts, drop `clutch roadmap gate` and phase-closing gap-review rows, automatically diagnose/fix/confirm blocked queued tickets (including cap-spent retries, premise fixes, and authoring/confirming P0 unblocking cause tickets) without asking, and close each phase once its rows merge by triaging pending non-`roadmap_row` box messages and authoring, linting, reviewing, confirming (`clutch ticket confirm --yes`), and running a phase-release ticket authored per project at that time that bumps the project version, tags the repo, pushes, and deploys with no push/deploy restriction; and (e) `clutch/specs/doc/facets/type/roadmap.md` omits `start`/`gate` blocks and `clutch roadmap accept`.
- compatibility: All `ask.KINDS` names, argument arities, `${state_dir}`/`${stem}`/`${ticket}` substitutions, MCP tool bindings, priority/snapshot queue-reading rules, `## Depends on` immediate-commit rules, and 20-merge session handoff rules remain intact.
- acceptance: All updated specs lint clean, render without unresolved `${` placeholders, name only existing `clutch` verbs and registered `clutch_*` MCP tools, and pass the updated prompt tests and new `tests/integration/test_ask_queue_automation.py`.
- tests: `tests/unit/test_specs.py`, `tests/integration/test_ask_queue_automation.py`, `tests/integration/test_ask_plan_drain.py`, `tests/integration/test_ask_plan_serve.py`, `tests/integration/test_ask_drain_loop.py`, `tests/integration/test_ask_drain_loop_agent.py`, `tests/integration/test_ask_plan_conduct_covered.py`, `tests/integration/test_ask_mcp_supervision.py`, `tests/integration/test_ask_plan_handoff.py`, `tests/integration/test_ask_plan_subagent_models.py`
- post-merge source of truth: `clutch/specs/implement.md`, `clutch/specs/ask/`, `clutch/specs/doc/facets/type/roadmap.md`, `clutch/docs/host-authoring.md`, `docs/how-clutch-works.md`

## Scope in / Scope out
In:
- Update `CORE_TEMPLATE` in `clutch/hostfiles.py` (`CORE_TEMPLATE` is 8,088 bytes at HEAD against the 8,192-byte cap, leaving 104 bytes of headroom; compress the `Never write a ticket from memory`, unrequested-work, diagnosis-prevention, supervising-session, chat-push, and engine-commit bullets so `len(CORE_TEMPLATE) <= 8192` while keeping all four headings and all phrases pinned by `test_hostfiles.py`, `test_hostfiles_docs_on_main.py`, `test_hostfiles_meta_rule.py`, `test_hostfiles_open_threads_rule.py`, and `test_hostfiles_duckdb_rule.py`, and using none of the forbidden host-specific terms `git.py`, `Pure Python`, `seams`, `journal`, `shell=True`, `clutch:core`):
  - In `## Ticket authoring`, state that roadmap-row tickets are confirmed immediately (`clutch ticket confirm --yes <stem>`) once `clutch ticket review <stem>` approves.
  - In `## Ticket authoring` and `## Diagnosis`, exempt active `drain` and `serve` supervision from pausing to ask the user about unrequested or class-prevention work: non-blocking ideas go to `clutch box suggest`, and an external cause blocking a queued ticket is authored, reviewed, and confirmed (`priority: P0`, ordered via `## Depends on` or `## Runs before`) immediately without asking.
  - In `## Ticket authoring`, replace the `- A supervising session...` bullet's `"It may not retry a stem with spent caps"` restriction so a supervising session automatically diagnoses (`clutch prompt diagnose`) and repairs blocked, invalid, held, `premise_failed`, `gate_failed`, cap-spent, or Reject-queue tickets per the `clutch prompt diagnose` or `clutch prompt drafts` Recommendation (editing the ticket, including goal/scope premise repairs and cap-spent retries, linting, reviewing to `approve`, and running `clutch ticket confirm --yes` or `clutch ticket reject --yes`) without asking; never edit a running ticket.
  - In `## Chat session conduct` and `## Engine conduct`, make `git push` and deploy restrictions conditional: ad-hoc interactive chat never pushes unless asked, and ordinary ticket branches do not push, but active `drain`/`serve` runs and phase-release/deploy tickets whose acceptance criteria require bumping version, tagging, pushing, or deploying are never blocked.
- Refresh the managed block in `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md` to match `CORE_TEMPLATE`, remove the `- **Phase order.**` bullet from `CLAUDE.md` and `AGENTS.md` outside the managed block, update `tests/unit/test_hostfiles_supervisor_verdicts.py` (asserting cap-spent stems are retried via reviewed edit + `clutch ticket confirm --yes` rather than `"It may not retry a stem with spent caps"`), regenerate `GOLDEN` in `tests/integration/test_hostfiles.py`, and create `tests/unit/test_hostfiles_queue_automation.py` checking the four updated `CORE_TEMPLATE` rules and byte cap.
- Update `clutch/policy.py::start_state` so `row == "roadmap_row"` returns `"draft"` only when `gate_bypass` is non-empty and otherwise returns `config.box_policy["roadmap_row"]`. Rewrite the changed assertions in:
  - `tests/unit/test_author_roadmap_row.py::test_roadmap_row_ignores_only_the_baseline` (rename or update so `state(reopen=True)`, `state(fence=["config.yaml"])`, and `state()` with `config.engine_plane_safety_inventory = []` assert `"confirmed"` for `row="roadmap_row"`, while `state(gate_bypass=["scope_fence"])` and `box_policy["roadmap_row"] = "draft"` still assert `"draft"`).
  - `tests/integration/test_policy.py::test_standing_go_uses_the_table_and_each_override_drafts` (in the loop over `BOX_POLICY_DEFAULTS`, assert `"confirmed"` when `row == "roadmap_row"` for `reopen=True`, `fence=("clutch/gates.py",)`, and `engine_plane_safety_inventory = []`, while asserting `"draft"` for `gate_bypass=("scope_fence",)` on all rows and `"draft"` on all four overrides for every non-`roadmap_row`).
  - Create `tests/unit/test_policy_roadmap_confirmed.py` testing `start_state` directly across `roadmap_row` vs non-`roadmap_row` for all override combinations.
- Read the frontmatter `version` from `clutch/specs/implement.md` on `main` (`"2.29"`) and bump it to the next minor version (`"2.30"`), update step 6 of `clutch/specs/implement.md` so `Do not push` applies unless the ticket's acceptance criteria explicitly require tagging, pushing, or deploying a release, and update `spec.meta.version` in `tests/unit/test_specs.py::test_implement_spec_consumer_read` (adding an assertion on the conditional release/deploy push clause).
- Update `clutch/docs/host-authoring.md` (`## Workflow` step 4) so roadmap-row tickets run `clutch ticket confirm --yes <stem>` immediately once `clutch ticket review` prints `approve` (and ad-hoc human authors run `clutch ticket confirm <stem>` once review approves), and update `clutch/specs/ask/author.md` to drop `clutch ticket confirm` from its `Never run` list and run `clutch ticket confirm --yes` immediately on approved roadmap-row tickets (and any split `${stem}-<part>` tickets).
- Update `clutch/specs/ask/diagnose.md`, `clutch/specs/ask/drafts.md`, `clutch/specs/ask/box.md`, and `clutch/specs/ask/running.md` so active `drain`/`serve` supervisors execute Recommendation steps immediately without waiting for `"go"` (`drafts.md` also confirms reviewed roadmap drafts immediately), waiting for `"go"` only in ad-hoc single-ticket interactive chat.
- Update `clutch/specs/ask/drain-loop.md`, `clutch/specs/ask/plan-ticket-drain.md`, and `clutch/specs/ask/plan-ticket-serve.md`:
  - Remove pre-start conduct-conflict halting (`run nothing until the owner answers`), `clutch roadmap gate <release>`, phase-closing gap-review P1 rows, and unconditional push/deploy bans.
  - Require automatic diagnosis (`clutch prompt diagnose <stem>`), repair per Recommendation (including cap-spent retries, false-premise edits to `## Goal / Why` or acceptance criteria when diagnosed, dependency repointing, and authoring/reviewing/confirming P0 cause tickets that unblock queued work), review, and `clutch ticket confirm --yes` / `clutch ticket reject --yes` without asking the owner.
  - In `Closing each phase:` of `plan-ticket-drain.md` and `plan-ticket-serve.md`, once all rows of the current phase/release are merged with nothing running or confirmed unrun, run Suggestion Box triage once for pending non-`roadmap_row` messages, then author (`clutch ticket new`), lint (`clutch ticket lint`), review (`clutch ticket review`), confirm (`clutch ticket confirm --yes`), and drain/serve a phase-release ticket whose content is authored per project at that time (for example `release-<version>`) to bump the project version number, tag the repository, push to the remote, and run the project's release/deploy commands (such as `clutch release bump` and `clutch release publish` or the host's deploy tooling) with no push or deploy restriction.
- Update `clutch/specs/doc/facets/type/roadmap.md` to omit `start` and `gate` blocks and `clutch roadmap accept`, and update `docs/how-clutch-works.md` sections 7.5 and 9.3 to match the new `roadmap_row` start-state policy and phase-closing release-ticket workflow.
- Update the existing prompt integration tests (`tests/integration/test_ask_plan_drain.py`, `tests/integration/test_ask_plan_serve.py`, `tests/integration/test_ask_drain_loop.py`, `tests/integration/test_ask_drain_loop_agent.py`, `tests/integration/test_ask_plan_conduct_covered.py`, `tests/integration/test_ask_mcp_supervision.py`, `tests/integration/test_ask_plan_handoff.py`, `tests/integration/test_ask_plan_subagent_models.py`) where they assert removed `clutch roadmap gate`, `Never push`, `phase-closing reviews`, or `run nothing until the owner answers` phrases, and create `tests/integration/test_ask_queue_automation.py` asserting:
  - `CLAUDE.md` and `AGENTS.md` contain no `Phase order` bullet;
  - `author` prompt requires `clutch ticket confirm --yes` for approved roadmap-row tickets;
  - `diagnose`, `drafts`, `box`, and `running` prompts instruct active `drain`/`serve` supervisors to execute Recommendation steps immediately without waiting;
  - `drain-loop`, `plan-ticket-drain`, and `plan-ticket-serve` contain no `clutch roadmap gate`, no `roadmap accept`, and no `run nothing until the owner answers`, require automatic diagnosis/repair/confirm of blocked tickets without asking, and instruct authoring/confirming/running a phase-release version-bump/tag/push/deploy ticket at phase close;
  - `clutch/specs/doc/facets/type/roadmap.md` contains no ```` ```gate ````, ```` ```start ````, or `roadmap accept`.

Out:
- Removing `clutch/roadmap.py` gate/start functions, `clutch/acceptance.py`, or the `roadmap gate` / `roadmap accept` CLI subcommands (delivered by dependent ticket `remove-roadmap-phase-gates`, which lists `automate-queue-rules-and-prompts` in `## Depends on`).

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
- tests/integration/test_ask_queue_automation.py
- tests/integration/test_ask_plan_drain.py
- tests/integration/test_ask_plan_serve.py
- tests/integration/test_ask_drain_loop.py
- tests/integration/test_ask_drain_loop_agent.py
- tests/integration/test_ask_plan_conduct_covered.py
- tests/integration/test_ask_mcp_supervision.py
- tests/integration/test_ask_plan_handoff.py
- tests/integration/test_ask_plan_subagent_models.py

## Acceptance criteria
1. `clutch.policy.start_state` returns `"confirmed"` (from `config.box_policy["roadmap_row"]`) for `row="roadmap_row"` even when `go=False`, `reopen=True`, `config.engine_plane_safety_inventory` is `[]`, or `fence` overlaps `config.engine_plane_safety_inventory`, and returns `"draft"` only when `gate_bypass` is non-empty or `box_policy["roadmap_row"] == "draft"`, while every non-`roadmap_row` class still returns `"draft"` under each override, checked by `./dev.py test tests/unit/test_policy_roadmap_confirmed.py tests/unit/test_author_roadmap_row.py tests/integration/test_policy.py`.
2. `CORE_TEMPLATE` in `clutch/hostfiles.py` is at most 8,192 bytes, specifies immediate `clutch ticket confirm --yes` for approved roadmap-row tickets, automatic diagnosis/repair/confirm of blocked queued tickets during `drain` or `serve` (including cap-spent stems, rather than `"It may not retry a stem with spent caps"`), no pause-to-ask during `drain`/`serve` supervision, and conditional push/deploy rules that do not block `drain`, `serve`, or release/deploy tickets; `CLAUDE.md`, `AGENTS.md`, and `hosts/fixture/CLAUDE.md` match `CORE_TEMPLATE`, and neither `CLAUDE.md` nor `AGENTS.md` contains `Phase order`, checked by `./dev.py test tests/unit/test_hostfiles_queue_automation.py tests/unit/test_hostfiles_supervisor_verdicts.py tests/integration/test_hostfiles.py tests/integration/test_core_supervisor_verdicts.py tests/integration/test_ask_queue_automation.py`.
3. `clutch/specs/implement.md` bumps its frontmatter `version` to the next minor above `"2.29"` on `main`, lints clean, and permits push/tag/deploy when explicitly required by a release/deploy ticket's acceptance criteria while preserving no-push for ordinary tickets, checked by `./dev.py test tests/unit/test_specs.py`.
4. `clutch prompt author` instructs confirming approved roadmap-row tickets with `clutch ticket confirm --yes` rather than forbidding `clutch ticket confirm`, `diagnose`, `drafts`, `box`, and `running` prompts instruct active `drain`/`serve` supervisors to execute Recommendation steps immediately without waiting for owner `"go"`, and `clutch/specs/doc/facets/type/roadmap.md` omits ```` ```gate ````, ```` ```start ````, and `roadmap accept`, checked by `./dev.py test tests/integration/test_ask_queue_automation.py tests/integration/test_ask_plan_drain.py`.
5. `clutch prompt drain-loop`, `clutch prompt plan-ticket-drain`, and `clutch prompt plan-ticket-serve` contain no `clutch roadmap gate`, no `roadmap accept`, no phase-closing P1 gap-row review, no pre-start `run nothing until the owner answers` halt, and no unconditional push/deploy block, require automatic diagnosis/repair/confirm of blocked queued tickets without asking, and instruct closing each completed phase by authoring, reviewing, confirming, and running a phase-release ticket that bumps the project version, tags the repository, pushes, and deploys, checked by `./dev.py test tests/integration/test_ask_queue_automation.py tests/integration/test_ask_plan_drain.py tests/integration/test_ask_plan_serve.py tests/integration/test_ask_drain_loop.py tests/integration/test_ask_drain_loop_agent.py tests/integration/test_ask_plan_conduct_covered.py tests/integration/test_ask_mcp_supervision.py tests/integration/test_ask_plan_handoff.py tests/integration/test_ask_plan_subagent_models.py`.

## Verification
```
./dev.py test tests/unit/test_policy_roadmap_confirmed.py tests/unit/test_author_roadmap_row.py tests/unit/test_hostfiles_queue_automation.py tests/unit/test_hostfiles_supervisor_verdicts.py tests/unit/test_hostfiles_docs_on_main.py tests/unit/test_hostfiles_meta_rule.py tests/unit/test_hostfiles_open_threads_rule.py tests/unit/test_hostfiles_duckdb_rule.py tests/unit/test_specs.py
./dev.py test tests/integration/test_policy.py tests/integration/test_hostfiles.py tests/integration/test_core_supervisor_verdicts.py tests/integration/test_ask_queue_automation.py tests/integration/test_ask_plan_drain.py tests/integration/test_ask_plan_serve.py tests/integration/test_ask_drain_loop.py tests/integration/test_ask_drain_loop_agent.py tests/integration/test_ask_plan_conduct_covered.py tests/integration/test_ask_mcp_supervision.py tests/integration/test_ask_plan_handoff.py tests/integration/test_ask_plan_subagent_models.py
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
