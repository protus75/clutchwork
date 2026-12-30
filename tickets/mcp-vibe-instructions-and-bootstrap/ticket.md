---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
- cross-project-roadmap-fold

## Context
- docs/workspace-mcp-plan.md#3.4
- docs/workspace-mcp-plan.md#4.
- clutch/ask.py::KINDS
- clutch/ask.py::DESCRIPTIONS
- clutch/ask.py::TAKES
- clutch/ask.py::render
- clutch/ask.py::resolve_prompt
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/mcp.py::ClutchMCPServer.dispatch
- clutch/antigravity.py::PLUGIN_RULES
- clutch/antigravity.py::portable_bundle_files
- clutch/antigravity.py::install_plugin
- clutch/docs/host-contract.md#Antigravity plugin
- clutch/docs/host-running.md
- README.md#Antigravity plugin
- tests/unit/test_mcp_protocol.py
- tests/unit/test_mcp_tools.py::test_prompt_argument_catalog
- tests/unit/test_antigravity_plugin.py::test_bundle_and_skills
- tests/integration/test_antigravity_plugin.py
- tests/integration/test_antigravity_bundle.py
- tests/integration/test_ask.py
- tests/integration/test_mcp_read_server.py

## On-demand
- AGENTS.md
- CLAUDE.md
- hosts/fixture/CLAUDE.md
- docs/how-clutch-works.md
- rules/AGENTS.md

## Goal / Why
Deliver `docs/roadmap.md` row 243 (`docs/workspace-mcp-plan.md` Phase 5): deliver ClutchWork's canonical vibe-coding workflow instructions dynamically via MCP `InitializeResult.instructions` and `clutch_prompt` (`vibe`, `fold`), update `clutch/antigravity.py::PLUGIN_RULES` (and the committed portable bundle `rules/AGENTS.md`) to the ~5-line IDE-global bootstrap rule outside project repositories, and remove the retired `<!-- clutch:core begin --> ... <!-- clutch:core end -->` Clutch rule blocks from project `AGENTS.md`, `CLAUDE.md`, and `hosts/fixture/CLAUDE.md`.

Today `clutch/mcp.py::dispatch("initialize", ...)` returns no `instructions`, `clutch/ask.py` has no `vibe` or `fold` prompt kinds, `clutch/antigravity.py::PLUGIN_RULES` still tells Antigravity to open the dashboard after drafting `tickets/<stem>/ticket.md`, and project conduct files (`AGENTS.md`, `CLAUDE.md`, `hosts/fixture/CLAUDE.md`) still carry the retired `clutch:core` block whose generator (`clutch/hostfiles.py`) was deleted in row 239. Moving Clutch workflow rules out of project repositories keeps `AGENTS.md`/`CLAUDE.md` dedicated to project domain rules while ensuring every MCP session receives up-to-date workflow guidance automatically.

## Boundary contract
### MCP initialize instructions and repo-free vibe/fold prompts (`clutch/mcp.py`, `clutch/ask.py`)
- disposition: extend
- owner: clutch/mcp.py, clutch/ask.py
- consumers: MCP clients (Antigravity, Claude Code), `clutch prompt vibe|fold` CLI, `tests/unit/test_mcp_protocol.py`, `tests/unit/test_mcp_tools.py`, `tests/integration/test_mcp_read_server.py`
- observable change: Define canonical `VIBE_INSTRUCTIONS` in `clutch/ask.py` and return `"instructions": ask.VIBE_INSTRUCTIONS` from `ClutchMCPServer.dispatch("initialize", ...)`. Add `"vibe"` and `"fold"` to `ask.KINDS`, `ask.DESCRIPTIONS`, and `ask.TAKES` (both `"none"`), backed by `clutch/specs/ask/vibe.md` and `clutch/specs/ask/fold.md`. Allow `ask.render("vibe" | "fold", "", config, repo)` when `config` and `repo` are `None` (appending `host_notes` only when `config is not None and config.ask_notes is not None`), and allow `clutch_prompt` and `prompts/get` for `"vibe"` and `"fold"` to render without a legacy `tickets/` checkout when `args.repo is None and self.default_repo() is None` (still refusing non-empty `stems` with `code="invalid_arguments"`).
- compatibility: Additive field `"instructions"` on MCP `InitializeResult` (standard MCP spec field); existing `TOOLS` catalog (38 tools) and all existing `ask.KINDS` remain unchanged. `clutch/__main__.py` dynamically builds `clutch prompt <kind>` subcommands from `ask.KINDS`, so `clutch prompt vibe` and `clutch prompt fold` gain CLI help and examples automatically.
- acceptance: `dispatch("initialize", {})` and `serve_stdio` include non-empty `"instructions"` naming `clutch_roadmap_fold`, `clutch_impromptu_add`, `clutch_prompt`, and `clutch_open_dashboard`; `prompts/list`, `prompts/get`, and `clutch_prompt` serve `"vibe"` and `"fold"` both with and without a `tickets/` checkout; `clutch_prompt(kind="vibe", stems=["x"])` returns `code="invalid_arguments"`.
- tests: `tests/unit/test_mcp_vibe_instructions_and_bootstrap.py`, `tests/integration/test_mcp_vibe_instructions_and_bootstrap.py`, `tests/unit/test_mcp_protocol.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_main_help.py`, `tests/integration/test_mcp_read_server.py`, `tests/integration/test_ask.py`
- post-merge source of truth: `clutch/ask.py`, `clutch/mcp.py`, `clutch/specs/ask/vibe.md`, `clutch/specs/ask/fold.md`

### Antigravity IDE-global bootstrap rule (`clutch/antigravity.py`, `rules/AGENTS.md`)
- disposition: replace
- owner: clutch/antigravity.py
- consumers: `clutch host antigravity`, `portable_bundle_files`, committed `rules/AGENTS.md`, `tests/unit/test_antigravity_plugin.py`, `tests/integration/test_antigravity_plugin.py`, `tests/integration/test_antigravity_bundle.py`
- observable change: Replace `PLUGIN_RULES` in `clutch/antigravity.py` with the concise (<= 6 lines) IDE-global bootstrap rule from `docs/workspace-mcp-plan.md` §3.4 directing chat not to edit code on `main` directly unless explicitly told to edit `main` inline, to default to updating `docs/` and calling `clutch_roadmap_fold` or queuing ad-hoc work with `clutch_impromptu_add`, and to load `clutchwork` MCP tools and open `clutch_open_dashboard` when reviewing queue state. Regenerate committed `rules/AGENTS.md` to match `portable_bundle_files(...)["rules/AGENTS.md"]`.
- compatibility: `install_plugin`, `portable_bundle_files`, `verify_plugin`, and `SKILLS` keep their exact signatures and file layouts; only the text of `PLUGIN_RULES` and committed `rules/AGENTS.md` changes.
- acceptance: `PLUGIN_RULES` has at most 6 non-empty lines, references `clutch_roadmap_fold`, `clutch_impromptu_add`, and `clutch_open_dashboard` (all in `mcp.TOOLS`), omits `tickets/<stem>/ticket.md`, and matches `rules/AGENTS.md` byte-for-byte.
- tests: `tests/unit/test_mcp_vibe_instructions_and_bootstrap.py`, `tests/unit/test_antigravity_plugin.py`, `tests/unit/test_antigravity_bundle.py`, `tests/integration/test_antigravity_plugin.py`, `tests/integration/test_antigravity_bundle.py`
- post-merge source of truth: `clutch/antigravity.py` (with `rules/AGENTS.md` rendered from it)

### Project conduct files free of Clutch core blocks (`AGENTS.md`, `CLAUDE.md`, `hosts/fixture/CLAUDE.md`)
- disposition: replace
- owner: AGENTS.md, CLAUDE.md, hosts/fixture/CLAUDE.md
- consumers: Agent CLIs reading repo conduct files, `tests/integration/test_contention_rules.py`, `tests/integration/test_ask_queue_automation.py`
- observable change: Remove the `<!-- clutch:core begin --> ... <!-- clutch:core end -->` block from `AGENTS.md`, `CLAUDE.md`, and `hosts/fixture/CLAUDE.md`, keeping all project-specific domain and repository rules intact. Update the "A rule has one of two homes." bullet in both `CLAUDE.md` and `AGENTS.md` to name the real v2 homes (project rules in `CLAUDE.md`/`AGENTS.md`; global Clutch workflow rules in `clutch/ask.py::VIBE_INSTRUCTIONS` / `clutch/specs/ask/` and `clutch/antigravity.py::PLUGIN_RULES`) instead of the deleted `clutch/hostfiles.py::CORE_TEMPLATE` and `clutch host core`.
- compatibility: `tests/integration/test_contention_rules.py` and `tests/integration/test_ask_queue_automation.py` continue to pass unchanged.
- acceptance: `AGENTS.md`, `CLAUDE.md`, and `hosts/fixture/CLAUDE.md` contain zero `clutch:core` markers and zero `CORE_TEMPLATE` or `clutch host core` references while keeping `# ClutchWork` / `# Score game` and the do-not-grow rules intact.
- tests: `tests/integration/test_mcp_vibe_instructions_and_bootstrap.py`, `tests/integration/test_contention_rules.py`, `tests/integration/test_ask_queue_automation.py`
- post-merge source of truth: `CLAUDE.md` (with `AGENTS.md` curated subset) and `hosts/fixture/CLAUDE.md`

## Scope in / Scope out
In:
- `clutch/ask.py`:
  - Define `VIBE_INSTRUCTIONS: str` with the concise canonical Clutch workflow guide from the workspace plan §3.4: never edit application code directly on `main` unless the user explicitly asks to edit `main` or do it inline this turn; default path 1 (planned/design changes) updates Markdown plans in `<project>/docs/` or `<workspace>/docs/` until settled, then calls `clutch_roadmap_fold`; default path 2 (urgent bugs, small tweaks, ad-hoc tasks) calls `clutch_impromptu_add` (splitting recurring bugs into instance + cause rows); call `clutch_prompt` (`vibe`, `fold`, `diagnose`, `roadmap`) for detailed procedures and `clutch_open_dashboard` to inspect queue state.
  - Add `"vibe"` and `"fold"` to `KINDS`, `DESCRIPTIONS`, and `TAKES` (both `"none"`).
  - In `render(kind, stem, config, repo)`: handle `kind in ("vibe", "fold")` by reading `(SPECS_DIR / "ask" / f"{kind}.md").read_text()` before resolving `config.state_dir` or `repo` so `config=None, repo=None` succeeds; append `host_notes` only when `config is not None and config.ask_notes is not None`.
  - Never mention `dev.py` in `clutch/ask.py`.
- Create `clutch/specs/ask/vibe.md` and `clutch/specs/ask/fold.md` (never mentioning `dev.py` and using no unescaped `${...}` placeholders):
  - `clutch/specs/ask/vibe.md`: detailed canonical vibe-coding workflow covering the inline-edit exception, default path 1 (design docs + explicit `clutch_roadmap_fold`), default path 2 (`clutch_impromptu_add` with instance + cause split for recurring bugs), checking workspace state with `clutch_service_status` / `clutch_project_list` / `clutch_open_dashboard`, and leaving project `AGENTS.md`/`CLAUDE.md` free of Clutch rules.
  - `clutch/specs/ask/fold.md`: detailed explicit doc-to-roadmap folding procedure covering editing `<project>/docs/*.md` or `<workspace>/docs/*.md` until settled, previewing with `clutch_roadmap_fold(paths=[...], dry_run=True)` and applying with `dry_run=False`, reviewing cross-project `Depends on` edges and `stale_plan` invalidations, and using `clutch_workspace_import` instead of contending on rendered `<workspace>/roadmap.md`.
- `clutch/mcp.py`:
  - In `ClutchMCPServer.dispatch("initialize", params)`: include `"instructions": ask.VIBE_INSTRUCTIONS` in the returned result dict.
  - In `ClutchMCPServer.call_tool`: before `self.checkout(args.repo)`, handle `name == "clutch_prompt" and args.kind in ("vibe", "fold") and args.repo is None and self.default_repo() is None` — refuse non-empty `args.stems` with `runner.Refusal(f"{args.kind} takes no stem", f"run clutch prompt {args.kind} with no stems", code="invalid_arguments")`, else render `text = ask.render(args.kind, "", None, None)` and return `{"text": text}, text`.
  - In `ClutchMCPServer.dispatch("prompts/get", params)`: when `kind in ("vibe", "fold") and args.get("repo") is None and self.default_repo() is None`, render `ask.render(kind, "", None, None)` without calling `self.checkout(...)`.
  - Coordinate with confirmed unmerged `dashboard-workspace-impromptu-views` (which edits `Dashboard`, `Snapshot`, `_workspace_snapshot`, `clutch_open_dashboard`, `clutch_snapshot`, `clutch_app_snapshot`, and `serve_stdio` in `clutch/mcp.py`): this ticket touches only `dispatch("initialize", ...)`, the `clutch_prompt` branch, and `prompts/get` in `clutch/mcp.py`, and adds zero entries to `TOOLS`, so either merge order works cleanly.
  - Never mention `dev.py` in `clutch/mcp.py`, and keep `clutch/mcp.py` unit coverage >= 90%.
- `clutch/antigravity.py` and committed `rules/AGENTS.md`:
  - Update `PLUGIN_RULES` in `clutch/antigravity.py` to the ~5-line IDE-global bootstrap rule from the workspace plan §3.4 (`# ClutchWork workflow` plus the concise paragraph naming `clutch_roadmap_fold`, `clutch_impromptu_add`, and `clutch_open_dashboard`, <= 6 lines total, zero `tickets/<stem>/ticket.md` text).
  - Regenerate committed `rules/AGENTS.md` to match `PLUGIN_RULES` byte-for-byte (verified by `tests/integration/test_antigravity_bundle.py`).
  - Keep `clutch/antigravity.py` unit coverage >= 90% and never mention `dev.py`.
- `AGENTS.md`, `CLAUDE.md`, `hosts/fixture/CLAUDE.md`:
  - Delete the `<!-- clutch:core begin --> ... <!-- clutch:core end -->` managed block from all three files so each starts with its project heading (`# ClutchWork` / `# Score game`).
  - Update the "**A rule has one of two homes.**" bullet in both `CLAUDE.md` and `AGENTS.md` (keeping both in sync per `CLAUDE.md` rule) to state that repo-specific rules live in `CLAUDE.md` and `AGENTS.md` while global Clutch workflow rules live in `clutch/ask.py::VIBE_INSTRUCTIONS` / `clutch/specs/ask/` and `clutch/antigravity.py::PLUGIN_RULES` (removing the stale `CORE_TEMPLATE` / `clutch/hostfiles.py` / `clutch host core` references).
- Documentation updates following the command and plugin changes:
  - `clutch/docs/host-running.md`: update the `mcp serve` row to mention `InitializeResult.instructions`, and update the `prompt` row to include `vibe` and `fold`.
  - `clutch/docs/host-contract.md`: update the `## Antigravity plugin` paragraph to describe the ~5-line global bootstrap `rules/AGENTS.md` (workflow via `clutch_roadmap_fold`, `clutch_impromptu_add`, and `clutch_open_dashboard`).
  - `docs/how-clutch-works.md`: add `prompt vibe` and `prompt fold` rows to the section 2 verb table.
  - `README.md`: update the `## Antigravity plugin` paragraph so it describes the global workflow bootstrap rule instead of the old ticket-drafting dashboard rule (keeping the `agy plugin install` and `agy plugin validate --strict .` commands intact).
- Update forced existing tests:
  - `tests/unit/test_mcp_tools.py`: add `"vibe"` and `"fold"` to the prompt kind tuple in `test_prompt_argument_catalog`.
  - `tests/unit/test_antigravity_plugin.py`: update the `rules/AGENTS.md` assertion in `test_bundle_and_skills` to check `clutch_roadmap_fold`, `clutch_impromptu_add`, `clutch_open_dashboard`, <= 6 lines, and absence of `tickets/<stem>/ticket.md`.
  - `tests/integration/test_antigravity_plugin.py`: update the expected `clutch_*` tool set in `antigravity.PLUGIN_RULES` from `{"clutch_open_dashboard"}` to `{"clutch_roadmap_fold", "clutch_impromptu_add", "clutch_open_dashboard"}`.
  - `tests/integration/test_ask.py`: add `"vibe"` and `"fold"` to the non-stem exclusion set in `test_each_kind_renders_stem_ticket_and_state_dir`.
- Create `tests/unit/test_mcp_vibe_instructions_and_bootstrap.py` (using `tmp_path` and in-memory fakes only; zero repo file reads, subprocesses, or sockets):
  - Asserts `ClutchMCPServer.dispatch("initialize", {})["instructions"] == ask.VIBE_INSTRUCTIONS` and `serve_stdio` returns `"instructions"` on `initialize`, containing `clutch_roadmap_fold`, `clutch_impromptu_add`, `clutch_prompt`, and `clutch_open_dashboard`.
  - Monkeypatches `ask.SPECS_DIR` to `tmp_path` with fake `ask/vibe.md` and `ask/fold.md` and tests: `ask.render("vibe", "", None, None)` and `ask.render("fold", "", None, None)` without `config`/`repo`, `ask.render("vibe", "", cfg, tmp_path)` appending `host_notes` when `ask_notes` is set, repo-free `clutch_prompt` and `prompts/get` for `"vibe"` and `"fold"` when no `tickets/` checkout exists, and `clutch_prompt(kind="vibe", stems=["extra"])` returning `isError=True` with `code="invalid_arguments"`.
  - Asserts `antigravity.PLUGIN_RULES` has `<= 6` lines, names `clutch_roadmap_fold`, `clutch_impromptu_add`, and `clutch_open_dashboard`, and omits `tickets/<stem>/ticket.md`.
- Create `tests/integration/test_mcp_vibe_instructions_and_bootstrap.py` (read-only repo-anchored via `Path(__file__).resolve().parents[2]`, no disk writes or subprocesses):
  - Asserts shipped `clutch/specs/ask/vibe.md` and `clutch/specs/ask/fold.md` render via `ask.render` and via `ClutchMCPServer.dispatch("tools/call", {"name": "clutch_prompt", ...})` with no `tickets/` checkout, and contain zero `${` placeholders or `dev.py` references.
  - Asserts `AGENTS.md`, `CLAUDE.md`, and `hosts/fixture/CLAUDE.md` contain zero `clutch:core` markers and zero `CORE_TEMPLATE` or `clutch host core` references, while keeping `# ClutchWork` / `# Score game`.
  - Asserts committed `rules/AGENTS.md` equals `antigravity.PLUGIN_RULES` and `<= 6` lines.

Out:
- Adding a new `clutch host claude` CLI subcommand (only `clutch/antigravity.py` is in row 243).
- Adding new MCP tool names to `clutch/mcp.py::TOOLS`.
- Editing `clutch/observe.py`, `clutch/ui/`, or `vscode-clutchwork/` (covered by `dashboard-workspace-impromptu-views`, row 244).
- Deleting historical `tickets/` files in this repository or editing `test-gate.toml` or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/ask.py
- clutch/mcp.py
- clutch/antigravity.py
- clutch/specs/ask/vibe.md
- clutch/specs/ask/fold.md
- rules/AGENTS.md
- AGENTS.md
- CLAUDE.md
- hosts/fixture/CLAUDE.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- docs/how-clutch-works.md
- README.md
- tests/unit/test_mcp_tools.py
- tests/unit/test_antigravity_plugin.py
- tests/unit/test_mcp_vibe_instructions_and_bootstrap.py
- tests/integration/test_antigravity_plugin.py
- tests/integration/test_ask.py
- tests/integration/test_mcp_vibe_instructions_and_bootstrap.py

## Acceptance criteria
1. `ClutchMCPServer.dispatch("initialize", {})` and `serve_stdio` return `"instructions"` equal to `clutch/ask.py::VIBE_INSTRUCTIONS` (not omitted or empty), naming `clutch_roadmap_fold`, `clutch_impromptu_add`, `clutch_prompt`, and `clutch_open_dashboard`, checked by `./dev.py test tests/unit/test_mcp_vibe_instructions_and_bootstrap.py tests/unit/test_mcp_protocol.py`.
2. `clutch/ask.py` exposes `"vibe"` and `"fold"` in `KINDS`, `DESCRIPTIONS`, and `TAKES` (`"none"`), renders `clutch/specs/ask/vibe.md` and `clutch/specs/ask/fold.md` through `ask.render`, `clutch_prompt`, and `prompts/get` even when no legacy `tickets/` checkout is active (refusing non-empty stems with `code="invalid_arguments"` rather than ignoring them), and `clutch prompt vibe` / `clutch prompt fold` pass CLI help and prompt-catalog parity tests, checked by `./dev.py test tests/unit/test_mcp_vibe_instructions_and_bootstrap.py tests/unit/test_mcp_tools.py tests/unit/test_main_help.py tests/unit/test_ask_host_prompts.py tests/integration/test_mcp_read_server.py tests/integration/test_ask.py tests/integration/test_mcp_vibe_instructions_and_bootstrap.py`.
3. `clutch/antigravity.py::PLUGIN_RULES` is at most 6 lines, names `clutch_roadmap_fold`, `clutch_impromptu_add`, and `clutch_open_dashboard` (omitting `tickets/<stem>/ticket.md`), and matches committed `rules/AGENTS.md` byte-for-byte, checked by `./dev.py test tests/unit/test_antigravity_plugin.py tests/unit/test_antigravity_bundle.py tests/integration/test_antigravity_plugin.py tests/integration/test_antigravity_bundle.py`.
4. `AGENTS.md`, `CLAUDE.md`, and `hosts/fixture/CLAUDE.md` contain zero `clutch:core` markers and zero `CORE_TEMPLATE` or `clutch host core` references while preserving their project rules (`test_contention_rules.py` and `test_ask_queue_automation.py` pass unchanged), checked by `./dev.py test tests/integration/test_mcp_vibe_instructions_and_bootstrap.py tests/integration/test_contention_rules.py tests/integration/test_ask_queue_automation.py`.
5. Unit coverage on `clutch/mcp.py` and `clutch/antigravity.py` stays at or above 90% and `clutch/ask.py` stays at or above 25% (without modifying `test-gate.toml`), and no file under `clutch/` mentions `dev.py`, checked by `./dev.py test tests/unit/test_mcp_vibe_instructions_and_bootstrap.py tests/unit/test_antigravity_plugin.py tests/unit/test_antigravity_bundle.py tests/unit/test_antigravity_mcp_path.py tests/unit/test_ask_host_prompts.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_auto_project.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_protocol.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_ui_state_history_limits.py --cov=clutch.mcp --cov=clutch.antigravity --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_mcp_vibe_instructions_and_bootstrap.py tests/unit/test_antigravity_plugin.py tests/unit/test_antigravity_bundle.py tests/unit/test_antigravity_mcp_path.py tests/unit/test_ask_host_prompts.py tests/unit/test_main_help.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_auto_project.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_protocol.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_ui_state_history_limits.py --cov=clutch.mcp --cov=clutch.antigravity --cov-branch --cov-fail-under=90
./dev.py test tests/integration/test_mcp_vibe_instructions_and_bootstrap.py tests/integration/test_antigravity_plugin.py tests/integration/test_antigravity_bundle.py tests/integration/test_ask.py tests/integration/test_mcp_read_server.py tests/integration/test_contention_rules.py tests/integration/test_ask_queue_automation.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- `InitializeResult` omits `"instructions"` or serves instructions that still direct chat to draft `tickets/<stem>/ticket.md`.
- `clutch_prompt` or `prompts/get` for `"vibe"` or `"fold"` fails when no legacy `tickets/` directory exists.
- `clutch/antigravity.py::PLUGIN_RULES` exceeds 6 lines, still names `tickets/<stem>/ticket.md`, or disagrees with committed `rules/AGENTS.md`.
- Any `<!-- clutch:core begin -->` / `<!-- clutch:core end -->` block survives in `AGENTS.md`, `CLAUDE.md`, or `hosts/fixture/CLAUDE.md`, or any file under `clutch/` mentions `dev.py`.
- Any test in `tests/unit/test_mcp_vibe_instructions_and_bootstrap.py` reads/writes outside `tmp_path`, spawns a subprocess, or opens a socket, or unit coverage on `clutch/mcp.py` or `clutch/antigravity.py` drops below 90%.
- Any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
