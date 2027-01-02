# Multi-project workspace, MCP memory, and vibe-to-roadmap pipeline: plan

Shift ClutchWork from per-repository ticket ceremony and file-locked state to a single global multi-project service where **the MCP server and its per-user DuckDB store act as live memory and stage handoff**. Interactive "vibe coding" no longer drafts `tickets/<stem>/ticket.md` files under repository rules: by default, chat sessions either update design documents across one or more registered projects and explicitly fold settled edits into a **combined roadmap**, or append ad-hoc work to a separate **impromptu tasklist**. One global `serve` process pulls from both lists—preferring impromptu work ahead of roadmap work—authors tickets in memory only a few ahead against current `main`, runs one or more non-conflicting tickets concurrently across projects, and lands a single clean squash-merge commit per finished ticket with zero Clutch dependencies or bookkeeping files in target repositories.

## Status

Draft plan recording owner architecture decisions from 2026-12-29 at base commit `448f6e4f`. Nothing in this plan is merged yet.

### Relationship to existing plans

- **Reshapes `0.8.0` ([engine-state-db-plan.md](engine-state-db-plan.md)):** Adopts its single per-user DuckDB writer service and lock retirement, **deletes** its Section 4 two-way Git `tickets/<stem>/ticket.md` export/import/watcher sync completely, and extends the database schema to own registered projects, impromptu rows, combined roadmap rows, authored tickets, and all stage handoffs (`run_record`, `checks`, `review`, `diagnosis`, `rework`, verdicts).
- **Subsumes external driver loops ([roadmap-driver-plan.md](roadmap-driver-plan.md), `clutch/specs/ask/plan-ticket-serve.md`):** Moves just-in-time authoring (`--ahead`) from an external chat-driven Suggestion Box loop into `serve`'s native multi-project scheduler across both `impromptu` and `roadmap`.
- **Connects `0.9.0` ([document-agent/plan.md](document-agent/plan.md)):** Uses its `revise`/`fold` trigger and `type/roadmap` synthesis facet as the explicit `clutch_roadmap_fold` bridge from multi-project `docs/` edits into the combined roadmap.
- **Extends `0.7.0` ([antigravity-plan.md](antigravity-plan.md)):** Turns `clutch mcp serve` (and the global `clutch` CLI) into thin stateless clients over the per-user service, serves canonical vibe-coding instructions dynamically via MCP `InitializeResult.instructions` paired with a ~5-line IDE-global bootstrap rule outside project repos, and updates the MCP App dashboard (`ui://clutch/dashboard.html`) for multi-project impromptu and roadmap views.

---

## 1. Goals and measure of success

### Problem and observed cost

1. **Per-turn ticket friction kills exploratory design.** `CORE_TEMPLATE` in `clutch/hostfiles.py` forces every interactive chat request into `tickets/<stem>/ticket.md` with boundary contracts, full scope fences, `ticket lint`, and `requisition_review` before an idea stabilizes, and cannot express coordinated changes across two repositories.
2. **File-based tickets and stage handoffs create lock contention and repo clutter.** Committing `ticket.md`, `run.md`, `checks.json`, `review.md`, `diagnosis.json`, and `rework.md` onto `main` requires `clutch.lock`, `commit.lock`, `journal.lock`, and `DaemonAdmission.exclusive` (causing multi-minute verdict and dispatch stalls such as the 6-minute confirm wait documented in `docs/engine-state-db-plan.md` §1) and leaves 5–10 `clutch(<stem>)` bookkeeping commits per ticket in target repositories.
3. **Per-project installs break zero-footprint hosts and Clutch self-hosting.** Requiring `uv run clutch` and `config.yaml` inside every target repository misfits non-Python projects and couples the running engine's `.venv` to the checkout under edit when one target project is an independent branch or newer version of Clutch itself.

### Optimization metrics and observable targets

- **Zero target-repository Clutch footprint:** Target repositories require `0` Clutch dependencies, `0` `tickets/` directories, and `0` `clutch:core` rule blocks in `AGENTS.md` / `CLAUDE.md`. Each merged ticket produces exactly `1` squash-merge commit on the target repository's `main`.
- **Sub-100 ms contention-free mutations:** `clutch_impromptu_add`, `clutch_roadmap_fold` row commits, and `clutch_ticket_confirm` / `clutch_ticket_reject` commit in `< 100 ms` against DuckDB while `N` implementations, checks, or merges run concurrently, with zero Git index locks taken on any target repository.
- **Impromptu precedence without wasted in-flight work:** When an unblocked impromptu row is added while roadmap work is running and queued, `0` running stages are killed mid-flight, and the impromptu row authors and occupies the next compatible execution slot ahead of every unstarted roadmap row.
- **Self-hosting isolation:** The global Clutch daemon authors, tests (`./dev.py test`), reviews, and merges a change in a separate Clutch checkout/branch without environment leakage or unplanned daemon self-upgrade.

---

## 2. Current state and scope

### What works today and is reused

- **Providers, evidence capture, and panels:** `clutch/providers.py`, `clutch/driver.py`, `clutch/panel.py`, `clutch/watchdog.py`, `clutch/redact.py`, and `clutch/evidence/*` handle multi-provider CLI/API execution, normalized event streams, immutable raw blob storage, secret redaction, cost accounting, and training export (`clutch/training.py`).
- **Git worktrees, conflict resolution, and parallel fence math:** `clutch/git.py`, `clutch/merge.py`, `clutch/mergequeue.py` (mechanical strategies, bounded `resolve` model repair + delta review, discard-and-rerun), `clutch/scheduler.py`, and `clutch/tickets.py::fences_overlap` already implement worktree isolation, scope-fence verification, and parallel conflict handling within one repository.
- **Project index and context selectors:** `clutch/index.py` and `clutch/context.py` build DuckDB symbol/heading indexes and resolve `path.py::Class.method` and `doc.md#Heading` context slices.
- **MCP server and Antigravity UI:** `clutch/mcp.py`, `clutch/ui/dashboard.html`, `clutch/graph.py`, and `clutch/antigravity.py` provide the pure-Python MCP server, MCP App dashboard, SVG graph layout, and global Antigravity plugin installer.

### What is retired

- `clutch/hostfiles.py`, `clutch host core`, and `CoreDriftGate` (no managed `clutch:core` block inside project `AGENTS.md` or `CLAUDE.md`).
- File-based `tickets/<stem>/` intake, outbox `lift` commits onto `main` (`run-record`, `checks`, `review`, `harvest`, `diagnosis`, `rework-proposal`), `CommitLock`, and `ticket_changed` file-watcher races.
- Per-checkout `clutch.lock` writer model and per-project `clutchwork` Python dependency requirement.
- Section 4 of `docs/engine-state-db-plan.md` (two-way Git export/import of `tickets/<stem>/ticket.md`).

### Explicit refusals and cuts

- **No automatic background doc-fold on file save.** Folding design doc edits into the combined roadmap runs only on an explicit `clutch_roadmap_fold` call when the user and chat settle a doc change (Owner decision 4A), preventing half-written paragraphs from spawning live tickets.
- **No mid-stage preemption kill.** Adding an impromptu task never kills a running `Implement`, `Check`, `Review`, or `Merge` stage; preemption acts at authoring and next-slot dispatch boundaries.
- **No cross-repo distributed Git transaction.** When Project B depends on Project A, `Depends on` (`project-a:stem`) orders Project A's merge strictly before Project B's ticket is authored and run. Clutch does not attempt speculative multi-repo lockstep rollbacks across already-merged `main` branches.
- **No multi-machine cloud state server.** The service is single-user, local-machine (`DuckDB` + Unix domain socket / local loopback), matching Clutch's local-main-is-blessed model.

---

## 3. Design and boundaries

### 3.1 End-to-end walkthroughs

#### Case A: Multi-project doc update -> combined roadmap -> parallel execution

1. **Vibe doc update:** In an Antigravity workspace spanning `clutch-next` (a feature checkout of Clutch) and `webapp` (a TypeScript app), the user discusses a cross-project feature. Guided by the 5-line global IDE rule and MCP `initialize` instructions, the chat agent edits `clutch-next/docs/webhook-plan.md` and `webapp/docs/build-status-plan.md`—writing zero tickets and zero code on `main`.
2. **Explicit fold (`4A`):** Once the user approves the doc edits, the chat agent calls `clutch_roadmap_fold(paths=["/path/to/clutch-next/docs/webhook-plan.md", "/path/to/webapp/docs/build-status-plan.md"])`. The service synthesizes three roadmap rows in DuckDB (`clutch-next:webhook-payload`, `clutch-next:webhook-retry`, and `webapp:status-webhook-consumer` depending on `clutch-next:webhook-payload`), atomically re-renders `<workspace>/roadmap.md`, and returns the diff summary to chat.
3. **Just-in-time authoring & parallel run:** The running global `serve` sees two ready rows in `clutch-next` with disjoint target areas, authors both tickets in DuckDB memory against `clutch-next` `HEAD` (holding `webapp:status-webhook-consumer` unauthored until `clutch-next:webhook-payload` merges), runs both `clutch-next` tickets in parallel worktrees using `clutch-next`'s own `./dev.py test`, merges `clutch-next:webhook-payload` as one clean squash commit on `clutch-next` `main`, and immediately authors and dispatches `webapp:status-webhook-consumer` against the freshly merged contract while `clutch-next:webhook-retry` finishes in parallel.

#### Case B: Impromptu task preempts queued roadmap work

1. While `serve` is running roadmap rows, the user notices a CSS regression in `webapp` and tells chat to fix it.
2. Chat calls `clutch_impromptu_add(project="webapp", stem="fix-header-overflow", kind="bug", priority="P0", content="...")`.
3. The service appends the row to `impromptu_rows` in DuckDB and atomically re-renders `<workspace>/impromptu.md` with the new row at the end.
4. `serve` lets the currently running `Implement` stage finish, pauses new roadmap authoring/dispatch where slots compete, immediately authors `webapp:fix-header-overflow` in memory, dispatches it into the first free slot without conflicting with `webapp` fences, merges the fix to `webapp` `main`, marks the row `~~merged~~` in DuckDB and `<workspace>/impromptu.md`, and resumes roadmap work.

---

### 3.2 Global installation, single daemon, and Clutch self-hosting (`2A`)

- **One global install:** Installed once per user (`uv tool install clutchwork` or `~/.local/share/clutch/venv/bin/clutch`), placing `clutch` on `~/.local/bin` and registering the global MCP server. Target projects contain no `clutchwork` dependency.
- **One per-user service (`clutch service`):** Owns the single read/write connection to `~/.local/share/clutch/state.duckdb`, the event cursor bus, and the unified `serve` scheduler loop. It starts **ready to serve automatically by default** (including when auto-started on demand by `ServiceClient`) — no `--serve` flag is required. The workspace folder is configured at daemon startup (typically via `CLUTCH_WORKSPACE` env var, or changed manually later) and is never required per command or MCP call. Listens over a per-user Unix domain socket (`$XDG_RUNTIME_DIR/clutch/service.sock`, fallback `~/.local/share/clutch/service.sock` with `0600` permissions).
- **Daemon controls & no `drain` in MCP/dashboard:** MCP tools and the dashboard control the per-user daemon with **Pause** (keep the daemon, dashboard, and queue mutations live while holding off new ticket dispatch), **Resume**, and **Stop** (shut down the daemon process; the next RPC auto-starts it ready to serve). `drain` and legacy per-repo engine start routing are removed from MCP and the dashboard (standalone CLI `drain` remains untouched for now).
- **Thin stateless clients:**
  - `clutch mcp serve` (spawned per IDE window over stdio) and `clutch <group> <verb>` (CLI) open zero DuckDB writers and hold zero repository locks; they auto-start the background service on demand if absent and forward typed RPC calls over the local socket.
  - Reloading or closing an IDE window never interrupts `serve`, loses memory, or orphans worktrees.
- **Environment isolation & Clutch self-hosting:**
  - Every registered project declares its checkout root and verification commands (`test_argv`, `gate_argv`, environment overrides) strictly in `<workspace>/workspace.yaml` (auto-detected on `clutch project add` from `pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, etc., with zero Clutch configuration files inside the target repository). When `serve` spawns host commands or provider CLIs inside `<worktree_root>/<project>/<stem>`, `child_env` strips the global Clutch service's own `VIRTUAL_ENV` and `PYTHONPATH` so the target project uses its own toolchain (`uv`, `pnpm`, `cargo`, `go`, etc.).
  - A checkout of an independent branch or newer version of Clutch is registered as an ordinary target project (e.g., `project: clutch-dev`). Merging tickets into `clutch-dev` **never** auto-restarts the global daemon into untested branch code; global installs and upgrades come **only from published PyPI releases** (`clutch self upgrade --from <version>` or `uv tool install --upgrade clutchwork`), never from local checkout paths. `clutch self upgrade` drains active stage calls cleanly, closes DuckDB, upgrades the global tool environment from PyPI, and re-execs the service.

---

### 3.3 Workspace folder and contention-free Markdown views (`1A` + `2A`)

A dedicated user-chosen workspace directory (ordinarily a small Git repository opened alongside or above project repos) holds cross-project configuration, cross-project design docs, and readable views of the two queues:

```text
<workspace>/
  workspace.yaml          # registered projects, provider routes, global concurrency & author_ahead caps
  docs/                   # cross-project architecture and feature plans
  roadmap.md              # one-way rendered Markdown view of combined multi-project roadmap
  impromptu.md            # one-way rendered Markdown view of append-ordered impromptu tasklist
```

- **Database is authoritative; Markdown tables are one-way atomic renders:**
  - Chat and `serve` mutate `roadmap_rows` and `impromptu_rows` only through the service's serialized DuckDB transactions (`clutch_roadmap_fold`, `clutch_impromptu_add`, `clutch_row_order`, and `serve` state transitions).
  - After each row transaction, the service renders `roadmap.md` and `impromptu.md` atomically (`write temp` -> `fsync` -> `replace`) and stamps a content digest header. Neither chat nor `serve` ever contends on editing a Markdown table row.
  - **Escape hatch for manual editor changes:** If a person edits `roadmap.md` or `impromptu.md` directly in an editor, the service detects the digest mismatch (refusing to silently overwrite unimported human edits on the next render, banking the render warning in status/dashboard) until the operator or chat runs `clutch_workspace_import`, which diffs the edited Markdown against the last rendered snapshot and applies row edits/appendices into DuckDB.
- **Row schemas (shared grammar, project-qualified, no phase gates):**
  - **Combined `roadmap.md`:** Grouped under `### <milestone>` headings (pure ordering groupings with **no** fenced `start` or `gate` blocks and **no** LLM `roadmap accept` holds, preserving the `remove-roadmap-phase-gates` policy) with 9 columns:
    `| # | Project | Stem | Owner | Kind | P | Depends on | Runs before | Content |`
  - **`impromptu.md`:** Single flat append-only table (new rows always added to the end with monotonic `#`):
    `| # | Project | Stem | Kind | P | Depends on | Runs before | Content |`
  - Cross-project references in `Depends on` and `Runs before` use `<project>:<stem>` (defaulting bare `<stem>` to the row's own `Project`) or `#<row_number>`. Completed rows render struck (`~~`) with merged commit short-SHA (`merged a1b2c3d`).
  - **Starting-state policy (`box-policy-defaults-draft` carry-forward):** Rows added to `impromptu_rows` and `roadmap_rows` are operator- or fold-authorized work and author into `confirmed` tickets, whereas machine-filed `suggestion_box` items (`failure_report`, `retro_finding`, `bug_report_*`, `suggestion`) default to `draft` so AI side-findings never self-dispatch without review.

---

### 3.4 Two-layer vibe-coding instructions outside project repositories (`1A`)

Project repositories keep `AGENTS.md` and `CLAUDE.md` 100% dedicated to project domain and code rules. Clutch workflow instructions reach chat sessions through two layers outside all project repositories:

1. **Canonical dynamic source — MCP Server (`clutch/mcp.py`):**
   - `InitializeResult.instructions` returns the concise authoritative Clutch workflow guide on every MCP handshake, backed by `clutch_prompt` (`vibe`, `fold`, `diagnose`, `roadmap`) for deeper procedures:
     - Never edit application code directly on `main` unless the user explicitly asks to edit `main` / do it inline this turn.
     - Default path 1 (planned / design changes): create or update Markdown plans in `<project>/docs/` (or `<workspace>/docs/` for cross-repo architecture), iterate with the user until settled, then call `clutch_roadmap_fold` to fold changes into the combined roadmap.
     - Default path 2 (urgent bugs, small tweaks, ad-hoc tasks): call `clutch_impromptu_add` to append tasks to `impromptu` (preferring split instance + cause rows for recurring bugs).
2. **Turn-1 bootstrap — ~5-line IDE-global rule outside project folders (`clutch/antigravity.py`):**
   - Installed once into `~/.gemini/config/plugins/clutchwork/rules/AGENTS.md` (and optional `~/.claude/CLAUDE.md` snippet via `clutch host claude`):
     > For repositories registered in ClutchWork, do not edit code on `main` directly unless explicitly told to edit `main` inline. Default to updating design docs (`docs/`) and calling `clutch_roadmap_fold`, or queuing ad-hoc work with `clutch_impromptu_add`. Load `clutchwork` MCP tools before making repository changes, and open `clutch_open_dashboard` when reviewing queue state.
   - Because this rule is static and under 6 lines, it never drifts as Clutch commands or schemas evolve; all detailed rules update automatically with the global MCP server.

---

### 3.5 Cross-project document updates and `clutch_roadmap_fold` (`4A`)

- **Direct editing of `docs/` in chat:** Design documents remain normal Git-tracked Markdown files in `<project>/docs/*.md` and `<workspace>/docs/*.md` so humans and chat agents can read, diff, comment on, and commit them freely without engine ceremony.
- **Explicit fold execution:** Calling `clutch_roadmap_fold(paths=[...], dry_run=False)`:
  1. Resolves each document's owning project (or workspace scope for `<workspace>/docs/`).
  2. Queries each affected project's DuckDB symbol/heading index (`clutch/index.py`) and reads current unsettled `roadmap_rows` and `impromptu_rows` from `state.duckdb`.
  3. Invokes the read-only `doc_fold` / `roadmap` synthesis surface (`clutch/specs/doc/facets/type/roadmap.md` extended for multi-project `Project` routing) to map added, revised, or deleted plan sections into concrete ticket-sized roadmap rows with `Project`, `Kind`, `Priority`, `Depends on` (including cross-project edges), `Runs before`, and discriminating outcomes.
  4. Preserves already-merged rows, in-flight rows, and stable row numbers; flags any currently authored-unrun ticket whose source plan section changed as `stale_plan` so `serve` re-authors/re-reviews it before dispatch; commits the row updates in DuckDB and re-renders `<workspace>/roadmap.md`.

---

### 3.6 DuckDB memory and fileless worker handoff (`2A`)

All mutable planning, ticket, and execution artifacts live in `~/.local/share/clutch/state.duckdb` (with immutable raw model transcripts/diffs kept in content-addressed `~/.local/share/clutch/evidence/` blobs referenced by digest):

| Table group | Authoritative tables | Replaces |
|---|---|---|
| **Workspace & Projects** | `projects (id, slug, root_path, default_branch, check_profile_json, active)` | Per-repo `config.yaml` discovery & `last-repo` file |
| **Planning Queues** | `impromptu_rows`, `roadmap_rows`, `row_dependencies`, `doc_provenance` | Repo-local `docs/roadmap.md` commits & `roadmap_row` box hacks |
| **Tickets & Revisions** | `tickets (ticket_id, project_id, stem, source_kind, source_row_id, state, current_rev, priority, kind)` and `ticket_revisions (ticket_id, rev, base_sha, spec_json, fence_json, boundary_json, review_status)` | `tickets/<stem>/ticket.md`, `intake`, `rework.md`, `ticket_changed` file hashes |
| **Execution & Handoffs** | `attempts (ticket_id, attempt_no, rev, worktree_path, branch_sha, stage, status, rung)` and `stage_handoffs (ticket_id, attempt_no, stage, payload_json, evidence_call_id, created_at)` | `run.md`, `checks.json`, `review.md`, `diagnosis.json`, `attempts/<n>/harvest.json`, `lift` commits |
| **Control, Box & Audit** | `verdicts`, `holds`, `suggestion_box`, `events_log (seq, ts, project_id, ticket_id, event_type, payload_json)` | `control/inbox/*.json`, `tickets/box/*`, `journal/*.jsonl` & `journal.lock` |

#### How worker stages hand off without files

1. **Author & Requisition Review (in memory):** `serve` runs the `author` surface with read-only access to the target project's `HEAD` (never writing to the checkout), validates the structured ticket JSON/Markdown against `tickets.lint` in memory, runs `requisition_review` against `HEAD` and active sibling tickets in DuckDB, and inserts an approved `ticket_revisions` row pinned to `base_sha`. When lint or `requisition_review` returns fixable findings (`snag`), `author_and_review` feeds `retry_findings` and `previous_reply` back into an automatic repair loop (up to 3 retries). If retries are exhausted, it runs Clutch's existing diagnosis and recovery rules automatically — escalating model tier or splitting the ticket via `rework` (`update` / `split`) when diagnosis calls for it — and escalates to a human only after automated recovery options are exhausted. Existing `snag` tickets are re-evaluated by this recovery path rather than left permanently parked.
2. **Implement (clean worktree + MCP/structured handoff):** `serve` creates `<state_dir>/worktrees/<project>/<stem>` at `HEAD`. The worktree contains **zero Clutch files**. The worker receives the ticket spec, resolved `Context` slices, and prior-attempt diagnosis lessons from DuckDB, edits project files and commits on the worktree branch, and submits its structured run record (`outcome`, `summary`, `rejected_simpler_approach`, `verification_ran`) via a run-scoped worker MCP tool (`clutch_worker_handoff`) or structured adapter reply directly into `stage_handoffs`.
3. **Check & Review (worktree diff + memory):** Check runs scope-fence validation (`git diff base_sha..branch` vs. `fence_json`—requiring zero `tickets/` exemptions because no `tickets/` files exist!), coverage/meta checks, and the project's test commands under that project's host-command semaphore, recording `checks` straight into `stage_handoffs`. Review judges the git diff against `ticket_revisions` + `checks` + `run_record` from memory and writes its verdict and findings to `stage_handoffs`.
4. **Diagnose, Supervisor Rework & Operator Verdicts:** On failure, Diagnose and Supervisor Rework operate purely over `stage_handoffs` and write new `ticket_revisions` rows in DuckDB. Operator `confirm`, `reject`, or priority/order adjustments in chat or the dashboard execute immediately in DuckDB without waiting for running stages or Git locks.
5. **Per-Project Merge Queue:** Each registered project has its own `MergeQueue` loop. Rebase onto `<project>/main`, mechanical/model conflict resolution (`clutch/merge.py`), post-rebase integration checks, and `git merge --squash` touch only that project's repository and commit once on `main` with clean trailers (`Clutch-Ticket: <project>:<stem>`, `Clutch-Row: impromptu#<n>|roadmap#<n>`).

---

### 3.7 Unified multi-project `serve` scheduler

One `serve` loop manages authoring and execution across all active registered projects:

1. **Strict priority hierarchy (`impromptu` before `roadmap`):**
   - **Tier 0:** Broken-main / confirmed flake-blocker fixes on an active project.
   - **Tier 1 (`impromptu`):** Unsettled `impromptu_rows` and their authored tickets, ordered by `Depends on`, `Runs before`, priority `P0`–`P3`, and append `#`.
   - **Tier 2 (`roadmap`):** Unsettled `roadmap_rows` in the current milestone and their authored tickets, ordered by `Depends on`, `Runs before`, priority `P0`–`P3`, longest downstream chain (`chain()`), and row `#`.
2. **Preemption without waste:**
   - Running stage calls finish normally.
   - Both the **authoring lookahead allocator** and the **execution slot dispatcher** drain ready Tier 1 (`impromptu`) items before considering Tier 2 (`roadmap`).
   - *Spare-slot backfill:* When all ready (dependency-satisfied, non-conflicting) Tier 1 items are already running or waiting on an overlapping fence, spare `max_runs` slots may dispatch ready Tier 2 tickets whose project fences and provider budgets do not contend with Tier 1 waiters.
3. **Bounded just-in-time authoring (`author_ahead`):**
   - `serve` keeps at most `author_ahead` (default `3`, reduced to `2` after a drift `premise_failed` until quiescence) confirmed-unrun tickets authored ahead across the active priority frontier.
   - A row is **author-eligible** only when:
     1. Every `Depends on` row (intra-project and cross-project) is `merged`.
     2. No currently running or confirmed-unrun ticket in the same project declares overlapping target paths (outside project `shared_paths`), preventing tickets from being authored against files an in-flight ticket is actively reshaping.
   - If an upstream merge in the same project touches files in an already-authored unrun ticket's `Context` or `Scope fence` before dispatch, `serve` marks that revision `needs_refresh` and runs an automatic incremental `requisition_review` / Rework refresh against the new `HEAD` before dispatching `Implement`.
4. **Two-level concurrency & conflict avoidance:**
   - **Global level:** Provider/model concurrency semaphores (`limits.concurrency`) and total slot ceiling (`scheduler.max_runs`) bound machine CPU/RAM and API quotas across all projects.
   - **Per-project level:** `fences_overlap` gates concurrent `Implement` runs within the same project; `host_command_lock[project_id]` and `merge_queue[project_id]` isolate test runs and `main` merges per repository so Project A and Project B never block each other.

---

### 3.8 Boundary ownership map

| Boundary | Canonical owner | Consumers | Disposition |
|---|---|---|---|
| Local RPC protocol & service lifecycle | `clutch/service.py` (new) | `clutch/mcp.py`, `clutch/__main__.py`, worker handoff bridge | **New owner** (retires `clutch/lockfile.py`, `clutch/inbox.py`, file-based `clutch/control.py`) |
| DuckDB schema & transactional state | `clutch/statedb.py` (new) | `service.py`, `serve.py`, `observe.py`, `stats.py` | **New owner** (replaces file-based `journal.py`, `journalcache.py`, `tickets.py` intake/disk I/O, `box.py` disk records) |
| Workspace registry & one-way `roadmap.md`/`impromptu.md` views | `clutch/workspace.py` (new, reusing table grammar from `clutch/roadmap.py`) | `service.py`, `mcp.py`, `serve.py` | **Reshapes `clutch/roadmap.py`** into multi-project + impromptu parser/renderer |
| Multi-project doc folding | `clutch/fold.py` (new, built on `clutch/specs/doc/` & `clutch/index.py`) | `mcp.py` (`clutch_roadmap_fold`), CLI `clutch roadmap fold` | **Connects `document-agent` plan** |
| Ticket grammar, fence math & boundary contract | `clutch/tickets.py` (pure validation, no checkout `tickets/` I/O) | `author.py`, `requisition.py`, `stages.py`, `scheduler.py` | **Retained & simplified** (deletes `intake` and file stamping) |
| Stage execution & memory handoffs | `clutch/runner.py`, `clutch/stages.py`, `clutch/mergequeue.py` | `serve.py` | **Refactored** to read/write `statedb` per `project_id` and drop `lift` commits |
| MCP tools, `initialize` instructions & dashboard | `clutch/mcp.py`, `clutch/observe.py`, `clutch/ui/`, `clutch/antigravity.py` | Antigravity, Claude Code, operator browser UI | **Extended** for dynamic vibe instructions, workspace/impromptu tools, and project filter tabs |

---

## 4. Implementation phases

### Cutover strategy (in-repository `v2` branch)

Tag the current working `main` state first as the frozen v1 baseline (installable globally via `uv tool install`), then build Phases 1–3 on a dedicated `v2` branch in this repository so `main` never enters a half-migrated state and no dual-path bridge code is required. Once Phase 3's fileless ticket and handoff pipeline passes the test suite end-to-end, merge `v2` onto `main`, delete legacy `tickets/` and `clutch/hostfiles.py`, and execute Phases 4–5 directly under the new architecture.

### Phase 1: Global service & DuckDB state foundation (`service-foundation`)
- **Entry:** Stable baseline tagged in this repository and `v2` branch created from it.
- **Deliverables:** `clutch/statedb.py` and `clutch/service.py` (single per-user DuckDB + Unix socket RPC, `ping`, on-demand startup, crash-safe `events_log`, project registration table); `clutch mcp serve` and CLI routing through the service; `child_env` stripping global Clutch venv variables from target project commands.
- **Observable exit:** Two concurrent MCP clients and one CLI call register two separate git repos, query status, and ping the service in `< 50 ms` with zero files written inside either target repo.

### Phase 2: Workspace folder, impromptu queue & one-way Markdown views (`workspace-queues`)
- **Entry:** Phase 1 exit met.
- **Deliverables:** `workspace.yaml` loader; `impromptu_rows` and multi-project `roadmap_rows` tables; `clutch_impromptu_add`, `clutch_row_order`, `clutch_workspace_import`, and atomic one-way rendering of `<workspace>/roadmap.md` and `<workspace>/impromptu.md` with digest tamper detection.
- **Observable exit:** Adding impromptu and cross-project roadmap rows via MCP atomically updates `impromptu.md` and `roadmap.md`; hand-editing `impromptu.md` triggers a `needs_import` notice and `clutch_workspace_import` reconciles the edit cleanly into DuckDB.

### Phase 3: Fileless tickets & worker MCP handoff pipeline (`memory-pipeline`)
- **Entry:** Phase 2 exit met.
- **Deliverables:** Pure in-memory `tickets.lint`, `author`, and `requisition_review` storing `ticket_revisions` in DuckDB; clean worktree execution with `clutch_worker_handoff` storing `run_record`, `checks`, `review`, `diagnosis`, and `rework` in `stage_handoffs` (raw transcripts still in `EvidenceStore`); deletion of `intake`, `lift` commits, `CommitLock`, and `hostfiles.py` / `CoreDriftGate`; clean squash-merge commit trailers.
- **Observable exit:** Running a ticket against an external repo with zero Clutch files lands exactly 1 squash commit on `main`, leaves `git status` clean, and records full run/check/review/evidence history inspectable via MCP and `clutch training export`.

### Phase 4: Unified multi-project `serve` with JIT authoring & impromptu priority (`unified-serve`)
- **Entry:** Phase 3 exit met.
- **Deliverables:** Native `serve` loop pulling from `impromptu_rows` + `roadmap_rows`, `author_ahead` window (default 3, drift backoff to 2), stale-ticket pre-dispatch refresh on upstream merge, Tier 1 (`impromptu`) over Tier 2 (`roadmap`) preemption + spare-slot backfill, cross-project `Depends on` gating, per-project `MergeQueue` and `host_command_lock`, and explicit `clutch self upgrade` replacing auto-handoff on target Clutch branches.
- **Observable exit:** Integration suite proves: (1) an impromptu row added mid-run dispatches ahead of queued roadmap rows without aborting an active stage; (2) Project A and Project B run and merge concurrently while a cross-project `B -> A` dependency waits for A's merge before authoring B; (3) global `serve` merges a ticket into a separate Clutch checkout without restarting itself.

### Phase 5: Cross-project doc fold, two-layer vibe rules & dashboard upgrade (`vibe-fold-cutover`)
- **Entry:** Phase 4 exit met.
- **Deliverables:** `clutch_roadmap_fold` synthesizing edits across 1+ project/workspace `docs/*.md` files into `roadmap_rows` with provenance; MCP `InitializeResult.instructions` + 5-line global IDE rule in `clutch/antigravity.py`; multi-project / impromptu / roadmap tabs in `ui://clutch/dashboard.html`; removal of legacy `tickets/` directory and `vscode-clutchwork/` if retired.
- **Observable exit:** Editing two related plan docs across two repos and calling `clutch_roadmap_fold` produces ordered cross-project roadmap rows that `serve` authors, runs, and merges unattended; `clutch mcp serve --check` and `./dev.py test` pass.

---

## 5. Initial deliverable breakdown

| # | Stem | Phase | Kind | P | Depends on | Discriminating check |
|---|---|---|---|---|---|---|
| 1 | `statedb-schema-and-service` | 1 | feature | P0 | | Unit + integration tests start `clutch service` on a Unix socket, execute concurrent transactions across 2 registered repos, and survive restart with intact state. |
| 2 | `mcp-and-cli-service-client` | 1 | feature | P0 | `statedb-schema-and-service` | `clutch mcp serve` and CLI observation/control verbs proxy through `service.sock` without opening DuckDB directly; target `child_env` contains no engine `VIRTUAL_ENV`. |
| 3 | `workspace-impromptu-roadmap-store` | 2 | feature | P0 | `mcp-and-cli-service-client` | `clutch_impromptu_add` and roadmap row mutations render `<workspace>/impromptu.md` and `<workspace>/roadmap.md` atomically; hand-edit detection + `clutch_workspace_import` round-trips edits. |
| 4 | `fileless-ticket-handoff-pipeline` | 3 | feature | P0 | `workspace-impromptu-roadmap-store` | Full Author -> Implement -> Check -> Review -> Diagnose/Rework -> Merge lifecycle runs with zero `tickets/` files in worktree or target `main` and 1 squash commit on merge. |
| 5 | `retire-host-core-and-file-intake` | 3 | chore | P1 | `fileless-ticket-handoff-pipeline` | `hostfiles.py`, `CoreDriftGate`, `tickets.intake`, `lift` commits, and `CommitLock` deleted; target repos without `AGENTS.md` markers pass all Check and Merge gates. |
| 6 | `serve-jit-author-and-impromptu-priority` | 4 | feature | P0 | `fileless-ticket-handoff-pipeline` | `serve` authors `author_ahead` rows from `impromptu` + `roadmap`, preempts queued roadmap work when `impromptu` arrives, and refreshes stale unrun revisions after upstream merges. |
| 7 | `multi-project-parallel-dispatch-merge` | 4 | feature | P0 | `serve-jit-author-and-impromptu-priority` | Per-project `MergeQueue` and `host_command_lock` run 2+ projects in parallel, enforce `<proj>:<stem>` dependencies, and disable implicit self-upgrade on target Clutch checkouts (`clutch self upgrade` added). |
| 8 | `cross-project-roadmap-fold` | 5 | feature | P1 | `multi-project-parallel-dispatch-merge` | `clutch_roadmap_fold` maps multi-repo `docs/*.md` edits into project-routed `roadmap_rows` with `doc_provenance` and cross-project `Depends on` edges. |
| 9 | `mcp-vibe-instructions-and-bootstrap` | 5 | feature | P1 | `cross-project-roadmap-fold` | `InitializeResult.instructions` serves canonical vibe workflow; `clutch host antigravity` installs the 5-line global bootstrap rule; project `AGENTS.md` carries zero Clutch rules. |
| 10 | `dashboard-workspace-impromptu-views` | 5 | feature | P2 | `multi-project-parallel-dispatch-merge` | MCP App dashboard renders project switcher/filter, Impromptu queue ahead of Roadmap queue, and DB-backed run/check/review artifacts. |

---

## 6. Settled owner decisions (2026-12-29)

| # | Question | Decision |
|---|---|---|
| 1 | Cross-project planning home | Dedicated user-chosen `<workspace>/` folder holds `workspace.yaml`, cross-project `docs/`, and rendered `roadmap.md` + `impromptu.md`, while repo-specific plans stay in `<project>/docs/`. |
| 2 | Installation & client surfaces | One global Clutch install exposing both the MCP server (default for AI IDEs/chat/dashboard) and the global `clutch` CLI talking to one per-user service; zero Clutch package dependency in target projects. |
| 3 | Vibe-coding instruction delivery | Canonical workflow instructions served dynamically by the MCP server (`InitializeResult.instructions` + MCP prompts), paired with a ~5-line IDE-global bootstrap rule outside project folders (`~/.gemini/config/plugins/clutchwork/rules/AGENTS.md`); zero Clutch blocks in project `AGENTS.md` / `CLAUDE.md`. |
| 4 | Doc-to-roadmap folding trigger | Explicit `clutch_roadmap_fold` tool call when a chat finishes settling a document update, never automatic background folding on file save. |
| 5 | Live memory, stage handoffs & queue files | Single per-user DuckDB service accessed via MCP is the sole live memory and handoff bus (zero `tickets/` files or `lift` commits); `<workspace>/roadmap.md` and `<workspace>/impromptu.md` are atomic one-way Markdown renders from DuckDB with explicit `clutch_workspace_import` for manual edits. |
| 6 | Repository & migration strategy | Refactor inside this repository: tag the current working baseline first, build Phases 1–3 on a dedicated `v2` branch until the fileless pipeline passes all tests, then merge to `main` and remove `tickets/`. |
| 7 | Per-project verification config | Stored strictly in `<workspace>/workspace.yaml` (auto-detected on `clutch project add`), requiring zero Clutch config files in target repositories and avoiding dual config paths. |
| 8 | Daemon startup & serving default (2027-01-01) | The per-user daemon (`clutch service`) starts ready to serve automatically by default (including on auto-start), immediately picking up queued `impromptu` and `roadmap` work without requiring `--serve` or a separate start step. |
| 9 | Workspace folder configuration (2027-01-01) | Workspace directory is configured at daemon startup (typically via `CLUTCH_WORKSPACE` env var, or changed manually later) and is never required per command or MCP call. |
| 10 | Daemon controls & `drain` removal (2027-01-01) | MCP and the dashboard expose **Pause**, **Resume**, and **Stop** for the daemon, and remove `drain` and legacy per-repo engine start routing (CLI `drain` left untouched for now). |
| 11 | Global install & upgrade source (2027-01-01) | Global Clutch installs and upgrades come only from published PyPI release versions, never from local checkout paths. |
| 12 | Authoring repair & automated recovery (2027-01-01) | In-memory `author_and_review` drives every item to a valid, approved ticket: it repairs lint and requisition `snag` findings automatically (up to 3 retries using `retry_findings` and `previous_reply`), then applies Clutch's existing diagnosis/recovery rules (model escalation or `rework` split) before ever escalating to a human. |
| 13 | MCP server owns all DB-backed ticket operations; retire ticket CLI commands (2027-01-01) | Everything the old CLI ticket commands did (inspect, revise, lint, order, confirm, reject) lives as endpoints on the MCP server backed by the daemon's DuckDB (`state.duckdb`) with zero on-disk ticket files. Retire the old ticket CLI commands instead of maintaining parallel CLI tools. |

---

## 7. Disposition of unfinished roadmap rows, future plans, and pending doc items

Audit against the repository journal at `96986cba` (`993` merged tickets): every non-provisional roadmap row in releases `0.4.0`, `0.5.0`, `0.6.0`, and `0.7.0` has already merged. Only `0.8.0` rows, `0.9.0` rows, two conditional rows (`56` and `152`), and four unscheduled plan/feedback documents remain unimplemented. Every item is accounted for below so nothing is silently dropped during the `v2` refactor.

### 7.1 Unmerged `docs/roadmap.md` rows (`0.8.0`, `0.9.0`, and conditional rows)

| Current roadmap rows | Source plan | Disposition in `v2` | How it lands or why it retires |
|---|---|---|---|
| **Rows `210`–`214`** (`state-verdict-ticket-service-r1`, `state-merge-queue`, `state-scheduler-sets`, `state-holds-pause`, `state-service-handoff`) | [engine-state-db-plan.md](engine-state-db-plan.md) (`0.8.0`) | **Superseded & absorbed into `v2.0` Phases 1, 3, and 4** | Retains the single per-user DuckDB writer service, `ping`, transactional scheduler/merge-queue/holds state, and lock retirement. Retires `engine-state-db-plan.md` §4's two-way Git `tickets/<stem>/ticket.md` export/import sync—the exact boundary that caused row `210` to fail on `tickets/<stem>/evidence/*` intake commit rules. |
| **Rows `35`–`41` & `200`** (`(re-measure)`, `journal-query-layer`, `journal-ports-*`, `journal-query-rule-gate`, `release-audit-080`) | [journal-sql-refactor-plan.md](journal-sql-refactor-plan.md) (`0.8.0`) | **Retired / subsumed by `clutch/statedb.py`** | Live state transitions and `events_log` write directly into `state.duckdb` SQL tables from `v2.0` Phase 1/3 onward, eliminating `.jsonl` segment folds without an in-memory JSONL bulk-loader or feature-freeze port window. An optional one-time `.jsonl` importer preserves historical pre-`v2` training and stats records. |
| **Rows `75` & `82`** (`doc-facet-registry`, `doc-fold-apply`) | [document-agent/plan.md](document-agent/plan.md) (`0.9.0`) | **Promoted into `v2.0` Phase 5 (`cross-project-roadmap-fold`)** | Tag-keyed facet lookup (`type/plan`, `type/roadmap`, `triggers/revise`) and `doc_fold` power explicit multi-project `clutch_roadmap_fold` into `<workspace>/roadmap.md`. |
| **Rows `76`–`81`, `83`, `84`, `86`** (`docset-manifest`, `isolated-readonly-call`, `doc-review-runner`, `doc-lenses-from-owner-prompts`, `doc-lens-automatable`, `doc-derive-fidelity`, `doc-render`, `doc-draft`, `plans-into-docsets`) | [document-agent/plan.md](document-agent/plan.md) (`0.9.0`) + [CLUTCH_FEEDBACK.md](CLUTCH_FEEDBACK.md) | **Carried forward to `v2.1` (Multi-Project Document Suite)** | Configured in `<workspace>/workspace.yaml` (`documents:` block) over any registered `<project>/docs/` and `<workspace>/docs/`. Incorporates the three `chunkydragon` extensions from `docs/CLUTCH_FEEDBACK.md` up front: (1) hashed Stage 0 derived render artifacts (HTML, Light/Dark viewport screenshots, DOM telemetry) attached to `docset.yaml` before `isolated-readonly-call`, (2) stratified `100%` mechanical + `full` + bounded `sample` manifest scopes, and (3) `scope: "systemic" | "page"` root-cause grouping in `findings_union`. |
| **Row `85`** (`doc-extension-menu`) | [document-agent/plan.md](document-agent/plan.md) (`0.9.0`) | **Replaced by MCP tools & MCP App actions (`v2.1`)** | Exposes `clutch_doc_*` MCP tools and dashboard actions instead of VS Code extension menu items. |
| **Row `228`** (`index-parquet-vss-sidecar`) | [antigravity-plan.md](antigravity-plan.md) (`0.9.0`) | **Carried forward to `v2.1` (global per-project index store)** | Stores lock-free `<state_dir>/indexes/<project_id>/{files,chunks,touches,calls}.parquet` + VSS/FTS sidecar under `~/.local/share/clutch/` (zero `.clutch/` index clutter in target repos) for concurrent reads by `clutch_index_query`, `clutch_roadmap_fold`, Author context suggestion, and `training export`. |
| **Row `87`** (`implement-best-of-n`, currently `rejected`) | [stage-panels-plan.md](stage-panels-plan.md) (`0.9.0`) | **Carried forward to `v2.2` (`P3`, optional)** | Simplified by `v2.0`'s fileless pipeline: candidate worktrees (`worktrees/<project>/<stem>-m<k>`) submit `stage_handoffs` and run Check in memory without main-branch outbox lifts; only the winning candidate enters `merge_queue[project_id]`. |
| **Conditional Row `56`** (`api-provider-client`) | [api-image-provider-plan.md](api-image-provider-plan.md) & [gemini-graphics-refactor-plan.md](gemini-graphics-refactor-plan.md) | **Carried forward to `v2.1` (independent graphics track)** | Runs G0 re-test of Gemini CLI 0.70+ image saving first; if CLI image saving still fails, adds HTTP seam, `generate` stage, `OpenRouterAdapter`, and `FalAdapter`, plus records `visual_baseline` GO in `state.duckdb`. Candidate renders stay in `EvidenceStore`/scratch; only the winning target asset path lands on the target repo's `main`. |
| **Conditional Row `152`** (`boundary-contract-lint`) | [boundary-contract-plan.md](boundary-contract-plan.md) (`0.6.0`) | **Kept conditional** | Promote only if post-`v2.0` in-memory `requisition_review` findings identify recurring structural boundary-contract errors a deterministic check can catch. |

### 7.2 Unscheduled standalone plans and pending doc/box items

| Document / item | Unimplemented scope | Disposition in `v2` |
|---|---|---|
| **[provider-roles-plan.md](provider-roles-plan.md)** (6 unscheduled tickets) | `review-cross-vendor-preference`, `box-suggest-dedup`, `box-decline-reason-codes`, `training-triage-downstream-label`, `training-eval-triage-lens`, `tier-router` | **Carried forward to `v2.1` over `workspace.yaml` & `state.duckdb`:** Cross-vendor review preference applies globally across all projects in `workspace.yaml`. Because human ad-hoc work goes directly to `impromptu`, `suggestion_box` in `state.duckdb` narrows to machine-discovered side findings (harvested pre-existing failures, flakes, retro findings); embedding/FTS dedup checks incoming suggestions against `impromptu_rows`, `roadmap_rows`, and `suggestion_box`. |
| **[remote-view-plan.md](remote-view-plan.md)** (unscheduled Tailscale/tablet web viewer) | Private loopback HTTP listener + responsive browser UI for Tailscale Serve | **Simplified & carried forward to `v2.1`:** `clutch service` already hosts all registered projects in `state.duckdb` and ships `clutch/ui/dashboard.html`. Adding an opt-in loopback HTTP listener (`clutch service --http 127.0.0.1:<port>`) exposes a multi-project remote viewer (switching across projects, `impromptu`, and `roadmap`) over Tailscale Serve without a separate single-repo reader process. |
| **[training-backup-plan.md](training-backup-plan.md)** (4 unscheduled tickets) | `clutch backup install|setup|probe|run` (`rclone-bin` append-only Google Drive backup) | **Simplified & carried forward to `v2.1`:** Storing `state.duckdb` and `evidence/` in `~/.local/share/clutch/` immediately prevents data loss when a project checkout is deleted. `clutch backup` backs up the single per-user store (partitioned by `project_id` / origin URL hash) to Google Drive for off-machine disaster recovery and multi-machine training export. |
| **In-flight `main` policy updates & pending Suggestion Box doc items** (`remove-roadmap-phase-gates`, `box-policy-defaults-draft`, `box-001195`..`box-001200`, stale Status line in `parallel-tickets-plan.md`) | Removing roadmap phase gates, defaulting non-queue Box rows to `draft`, and cleaning up stale phase-gate/delegation prose in `roadmap-driver-plan.md` and `antigravity-plan.md` | **Absorbed directly into `v2.0`:** `<workspace>/roadmap.md` has zero phase gates (`§3.3`), `suggestion_box` defaults to `draft` (`§3.3`), `parallel-tickets-plan.md` rows `166`–`168` are already merged, and `v2.0` Phase 4–5 retires the legacy chat-driven `plan-ticket-serve` / phase-gate ceremony that `box-001195`..`box-001200` flag. |

### 7.3 Post-cutover `v2.1` roadmap queue (seeded into `<workspace>/roadmap.md` after `v2.0` Phase 5)

Once `v2.0` Phases 1–5 merge to `main`, the remaining unimplemented capabilities enter `<workspace>/roadmap.md` under `v2.1` in four independent parallel tracks:

1. **Index & Provider Routing Track:** `index-parquet-vss-sidecar` -> `review-cross-vendor-preference`, `box-suggest-dedup`, `box-decline-reason-codes`, `training-triage-downstream-label`, `training-eval-triage-lens` (with `tier-router` gated on eval GO).
2. **Multi-Project Document & Web-Review Track:** `docset-manifest` (with Stage 0 render artifacts & stratified scopes from `CLUTCH_FEEDBACK.md`), `isolated-readonly-call`, `doc-review-runner` (with systemic root-cause rollup), `doc-lenses-from-owner-prompts` (including `web-page` and `web-set` lenses), `doc-lens-automatable`, `doc-derive-fidelity`, `doc-render`, `doc-draft`, `mcp-doc-tools`.
3. **Graphics & API Image Track:** `gemini-cli-image-retest-g0` -> (if needed) `api-image-generate-stage` (`OpenRouter` + `fal.ai`) -> `visual-baseline-go`.
4. **Operations & Remote Access Track:** `service-tailscale-http-viewer` (`remote-view-plan.md`) and `training-gdrive-backup` (`training-backup-plan.md`), with `implement-best-of-n` (`P3`) remaining optional in `v2.2`.
