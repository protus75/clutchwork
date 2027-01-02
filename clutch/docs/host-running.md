<!-- clutch:meta
schema: clutch.meta/1.0
kind: guide
purpose: Operator guide to running ClutchWork on a host: which verbs work while serve runs, writer-lock rules, and the channels and classes for reporting clutch problems upstream
relates: [clutch/docs/host-contract.md]
owner: clutch/docs/host-contract.md
verified: 0ed84c10
hash: 581cd2e4a540daa402b21dd5083454e7a028ab49fd97798168f20743fe44b34d
-->
# Running ClutchWork on a host

From the host checkout root, with clutch [installed](host-contract.md#install) and `config.yaml` set up as in the [host contract](host-contract.md), run:

```sh
uv run clutch host doctor
uv run clutch engine serve
```

Use the same prefix for the other verbs below; for example, `clutch provider install` reports provider CLIs. For file-backed tickets, run from the host checkout. Put `--config PATH` before the verb to select a different config. File-backed `engine serve` runs until `engine kill`, `engine stop`, or Ctrl-C. `engine drain` is a finite run to quiescence. Closing its terminal, SIGTERM, or Ctrl-C ends it as `engine kill` does. Serve stops on SIGHUP as it does on Ctrl-C: an unjournaled stop that the next start reconciles. A running serve picks up config edits and new ticket files live. Drafts, including a new hand-written ticket authored `state: draft`, wait for `ticket confirm`.

| Verb | Works while serve runs? | What it does |
|---|---|---|
| `view watch` | Yes | Show the live text view; `--once` prints one view. |
| `service ping` | Yes | Check the per-user service and start it with --start. |
| `service serve` | Yes | Run the per-user service in the foreground, serving registered projects’ impromptu and roadmap queues with UnifiedServe by default. Use `--workspace DIR` (or `CLUTCH_WORKSPACE`) for settings and queue views and `--http HOST:PORT` for the read-only loopback dashboard. |
| `service status` | Yes | Show service, projects and tickets. Filter projects with --active-only and tickets with --project SLUG. |
| `service stop` | Yes | Stop the per-user service if running. |
| `self upgrade` | Yes | Drain the per-user service, close DuckDB, upgrade the global Clutch tool environment from --from PATH_OR_VERSION, and restart the service. |
| `project add` | Yes | Register a project and auto-detect its check profile. Use --workspace DIR or CLUTCH_WORKSPACE to save workspace.yaml. Override the slug and branch with --slug and --branch. Defaults are the directory name and main. |
| `project list` | Yes | List registered projects. Use --active-only to select active projects. |
| `mcp hook-repo` | Yes | Read Antigravity hook input and remember the active Clutch project; no config or lock required. |
| `mcp serve` | Yes | Run the stdio MCP server with read tools including project index search, ticket, Suggestion Box, detached engine-control tools, app-only UI verdict tools, `clutch_doc_*` document tools for the dashboard Documents panel, and MCP Prompts. It sends the ClutchWork workflow in `InitializeResult.instructions` and serves the MCP App resource ui://clutch/dashboard.html and tools clutch_open_dashboard, clutch_app_snapshot, and clutch_app_stats. Supported mutations submit to the running engine's inbox when its lock is held. `--check` verifies the dashboard and tools without serving. |
| `view snapshot` | Yes | Print the JSON snapshot; `--merged-limit`, `--resolved-box-limit` and `--steps-limit` accept a count or `all` (configured defaults are 20). |
| `view status` | Yes | Show the journal projection and evidence warning; `--resolved-box-limit` accepts a count or `all`, and `--short` omits resolved rows. |
| `view stats` | Yes | Show the read-only health and efficiency projection, including serve utilization, concurrency, check overlap figures and merge durations split into clean merges and merges that re-ran post-rebase gates; `--split` compares premise failures, rework and duplicate-owner findings before and after a timezone-aware timestamp. It also breaks ticket outcomes, timing and AI share down by inserted-line size, and incomplete implements by diagnosis verdict and fast-quit versus timeout/cap cause. |
| `view events` | Yes | Stream actionable engine changes after a silent baseline; `--once` returns JSON, `--cursor` resumes, and `--timeout` sets the wait in seconds. |
| `ticket lint` | Yes | Validate tickets and graphics judge independence without writing. |
| `engine retro` | Yes | Run a retro report only when invoked, now or queued on the running engine; status and doctor report overdue thresholds. |
| `engine calibrate` | Yes | Run only when invoked; status and doctor report overdue calibration. Journal and print, per provider and model, the median estimate and the median and 90th-percentile actual Implement minutes of the last `calibration.every` completed Implement calls. |
| `host antigravity` | Yes | Install or refresh the global Antigravity plugin (or `--plugin-dir PATH`), or write workspace skills with `--workspace`. `--verify` checks the installed plugin. |
| `host doctor` | No | Inspect setup, including parallel provider concurrency, graphics judge independence and panel provider concurrency; its lock probe reports a held lock as a failure and excess evidence size as a warning. Warns when the installed Antigravity plugin MCP configuration drifts or its executable cannot resolve. Also reports overdue retro and calibration reminders without running them. |
| `prompt` | Yes | Use `doc-plan [files...]` to guide a plan discussion and hand off to `clutch doc draft`. Use `prompt vibe` for the chat workflow and `prompt fold` for turning settled plans into roadmap rows. List prompts with `prompt list` and render host prompts with `prompt host <name> [stem]`; render an operator prompt for a ticket, a new ticket stem (`author`), named box IDs, all committed drafts, the drain loop, the plan-ticket-drain or plan-ticket-serve kickoff, or roadmap creation and maintenance without writing state; both plan kickoffs require explicit Sonnet selection for Claude subagents; follow the roadmap prompt with `clutch roadmap status` and `clutch prompt plan-ticket-drain`. |
| `provider probe` | Yes | Probe declared providers and models. |
| `provider install` | Yes | Install named provider CLIs into the host project as pnpm dev dependencies; with no names, report each adapter's package, location, and version; non-pnpm providers are installed separately. |
| `config init` | Yes | Print a suggested `config.yaml` from the provider CLIs found and the models they serve; `--write` creates `config.yaml` when none exists. |
| `config update` | Yes | List the model names each declared provider serves and say which configured names are current, replaced, or not served; reports names as unverified when the listing is empty with a problem; writes nothing. |
| `doc facets` | Yes | List document triggers and facets without configuration or a lock. Filter with `--dimension` or `--trigger` and use `--json` for structured output. |
| `doc render` | Yes | Render Markdown as HTML (default), PDF with `documents.render.pdf`, or unchanged Markdown. Select `--format`, `--theme` for HTML or PDF, `--out`, `--workspace` or `--json`. |
| `doc draft` | Yes | Draft canonical Markdown and `docset.yaml` with configured providers and no writer lock. Use `--from` for files, globs or indexed topics and `--out DIR` for the destination. Review both files before using `--overwrite`. |
| `doc derive` | Yes | Derive Markdown from a docset with configured providers and no writer lock. Use `--stale` to rebuild affected documents with recorded facets or choose `--type` and `--audience`, optionally `--tone examples --examples PATH ...`, `--out PATH` or `--json`. Review local edits before using `--discard-edits`. The command records the fidelity verdict and report in `docset.yaml`. |
| `doc fold` | Yes | Propose canonical edits from a diverged document with an optional `--base PATH` snapshot. Inspect the patch and JSON under `reviews/`. Requires configured providers and takes no writer lock. |
| `doc apply` | Yes | Propose edits from a report with configured providers and optional `--docset PATH`. For a proposal JSON, use `--accept` with an optional edited `--patch PATH`, or `--reject`. Decisions require no configuration. No writer lock. |
| `doc status` | Yes | Check derived documents and render artifacts without configuration or a lock. Pass paths or search a workspace with `--workspace` and optional `--project`. Use `--json` for section details. |
| `help` | Yes | Print a command's help and examples; `clutch --help <command>` does the same. |
| `host docs` | Yes | Print the installed host guide paths and their purposes. |
| `config migrate` | Yes | Validate and migrate an older config. |
| `engine pause` | Yes | Ask the running engine to pause admission. |
| `engine resume` | Yes | Ask the running engine to release its current hold. |
| `engine kill` | Yes | Ask the running engine to stop at a safe point. |
| `engine stop` | Yes | Finish active work and exit. |
| `ticket review` | Yes | Review the named ticket on `main`, leaving pending edits untouched. |
| `box suggest` | Yes | File an idea. With `index.embed`, review near-duplicates at or above `--threshold`, count one with `--duplicate-of` or skip comparison with `--force`. |
| `box issue` | Yes | Print a prefilled GitHub new-issue link for a critical clutch bug or a process gap; submits nothing. |
| `context suggest` | Yes | Suggest files and sections for a ticket from the index; `--require` exits 1 when none are suggested. |
| `index build` | No | Build or refresh the project index under the writer lock. |
| `index query` | Yes | Search indexed repository chunks read-only without a lock. |
| `meta refresh` | Yes | Insert or refresh configured file metadata without taking a lock. |
| `meta check` | Yes | Report metadata findings without writing. |
| `meta fill` | No | Fill metadata using a read-only model under the writer lock. |
| `roadmap` | No | Use `roadmap fold [--workspace DIR] [--milestone NAME] [--dry-run] PATH [PATH ...]` to fold settled plan tables through the service or preview changes with --dry-run. Author ready rows with `roadmap author [--ahead N]` and maintain their links. `roadmap merged` checks named stems, a release's rows, or a count of tickets merged since a tag, exits 0 when they hold and 1 otherwise, writes nothing, and works while serve runs. With `--parallel`, `roadmap merged` counts only merges whose run overlapped another run and fails when any such ticket spent its conflict-rerun limit. `roadmap status` prints, per release, the rows merged, authored, ready, and blocked, then the next rows to author and the waiting rows. It writes nothing and works while serve runs. |
| `box triage` | Yes | Make one pass over named pending box IDs, or all pending messages. |
| `release ship` | No | Bump the minor version, commit and tag it, journal the release, optionally publish, then run packages; takes the writer lock. |
| `release publish` | No | Run configured `release.pre_build` commands before building the release tagged at HEAD and upload only with `release.publish: true`; never bumps. |
| `release bump` | No | Bump the version with `--minor` or `--patch`, write a new `CHANGELOG.md` section, check, regenerate and commit the Antigravity plugin bundle when present together with `pyproject.toml` and `uv.lock`, and tag `v<version>`; publishes nothing. |
| `box dismiss` | No | Dismiss named box IDs without a model call. |
| `evidence show` | Yes | Print call envelopes and stored normalized event lines. |
| `evidence schema` | Yes | Print the JSON Schema for start, end or event records. |
| `evidence renormalize` | Yes | Rebuild current normalized views from stored raw stdout, preserving older normalizer ids; count skipped calls. |
| `evidence prune` | No | Take the writer lock and prune oldest eligible blobs to the target, printing sizes before and after. |
| `evidence coverage` | Yes | Print known-event percentages and unknown native types by provider and CLI version, and unknown-major-version skip counts. |
| `evidence captures` | Yes | List ticket captures or print one by attempt and name. |
| `backup install` | Yes | Install rclone-bin and print its version. |
| `backup setup` | Yes | Sign in interactively and verify the Google Drive folder. |
| `backup probe` | Yes | Check rclone, its config and remote folder access. |
| `backup run` | Yes | Append new training records. Use `--dry-run` to preview, `--data-dir PATH` to select the store and `--evidence` to include raw blobs and calls. |
| `training export` | Yes | With `--require-records`, exit 2 after export if any requested kind has no records. With `--kinds` choose implement, preference, review, diagnosis, ticket, conflict, or triage; `--since DATE` filters by call date. Triage labels reflect operator overrides. For an `author` verdict resolved as `ticket`, export follows the resolution link in the project's `state.duckdb` records. A merged ticket gets `merged`, a rejected ticket gets `negative`, and all other states get `neutral`. If the state is unavailable, the label is `neutral` unless first-parent Git history shows the ticket merged. Ticket records include an `authored_by` filter; human tickets without a linked author call are omitted. Exports labelled training records from evidence and merged commits; implement records include a tool-call trajectory unless `--no-trajectory` is set, and `file_purposes` for changed paths found in the index. |
| `training eval` | Yes | Replay held-out review or triage prompts and print agreement to stdout. Triage skips neutral labels. Eval exits 2 if no record was scored and writes no journal, evidence, engine log or state database. |
| `coverage map` | Yes | Runs `review.coverage_map.argv` and writes `<state_dir>/coverage-map.json`; exits 0 on success or 2 on refusal. |
| `coverage gate` | Yes | Run a unit command and check its coverage report. |
| `ticket new` | Yes | Create and lint a ticket skeleton. |
| `ticket order` | Yes | Validate and edit a ticket's priority or runs-before ordering. |
| `engine run` | No | Validate the named ticket and run it through the pipeline. Stage artifacts stay uncommitted in the ticket worktree until cleanup. |
| `ticket confirm` | Yes | Apply or publish a keep verdict after interactive confirmation. Submission is not applied completion; serve applies ticket verdicts during active Check or model work. |
| `ticket reject` | Yes | Apply or publish a reject verdict with an optional `--reason` after interactive confirmation. Submission is not applied completion; serve applies ticket verdicts during active Check or model work. |
| `engine drain` | No | Run eligible tickets to quiescence. `--detach` runs in its own session, surviving terminal or editor closing, and appends output to `<state_dir>/drain.out`. |
| `engine serve` | No | Use `--workspace DIR` to run UnifiedServe through the per-user service. `CLUTCH_WORKSPACE` selects this mode when both `--config` and checkout `config.yaml` are absent. In workspace mode `--detach` starts processing over RPC and `service stop` drains it. For file-backed tickets, `--detach` runs in its own session, surviving terminal or editor closing, appends output to `<state_dir>/serve.out`, and briefly checks startup or reports an immediate refusal. |

Stop file-backed serve before `evidence prune`, `index build`, `roadmap author`, `box dismiss`, `release bump`, `release publish`, `release ship`, `engine run`, `engine drain`, or another `engine serve`: each takes the writer lock outright and refuses while it is held. `host doctor` also needs the lock available to pass its probe. There is one writer per host; the kernel releases its lock when the holder exits. Never delete `clutch.lock`—wait for or stop the holder instead.

## Private dashboard

If the service is already running, use `clutch service stop` first. Run `clutch service serve --http 127.0.0.1:8787` and open the loopback URL or use [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) for private HTTPS with `tailscale serve 8787` (`tailscale serve https / http://127.0.0.1:8787` on older clients). Restrict tailnet access to trusted readers. Do not enable Funnel. `engine stop` does not stop the viewer. Ctrl-C or `service stop` drains the workspace loop and stops the viewer. A separate checkout daemon keeps running.

## Reporting a clutch problem upstream

| Channel | Carries | Ends as |
|---|---|---|
| Suggestion Box (`clutch box suggest`) | The host's own work | A host ticket |
| Host bug reports (`report_inbox`) | The host application's bug reports | A `bug_report` box message, then a host bug ticket |
| Upstream issue (`clutch box issue`) | A critical clutch bug or a process gap, confirmed by the person | A GitHub issue on the clutch repository |

Critical classes:

- `state-loss`: clutch loses or corrupts committed work, tickets, the journal, or git state.
- `secret-leak`: a configured secret reaches a log, journal, prompt, commit, or a process that should not have it.
- `bad-merge`: clutch merges work that failed a hard gate or review, or changed files outside the fence.
- `engine-stuck`: serve or drain cannot run any ticket on a setup `host doctor` passes, and no documented verb releases it.
- `wrong-refusal`: clutch refuses a valid config or ticket with a paved road that cannot be followed.

- `process-gap`: a clutch prompt spec, gate, or process flaw that cost a real run an Implement attempt, a review cycle, or an escalation. The body names the clutch file at fault and the run evidence (attempt count and review findings showing the gap), leaving out the host-private material listed below. A bare idea with no run that paid for it is named to the user in chat and goes nowhere else.

Name any other clutch problem to the user in chat; it goes nowhere else. A session never files a clutch defect to the host's Suggestion Box.

The body contains the clutch file and line, gate or spec text or refusal message, and minimum host detail needed to reproduce. Leave out host-private code or data, ticket files, run records, `host doctor` output, and host paths. The verb appends a version footer and scrubs configured provider secrets only when config loads.

With the user's agreement, a chat session runs `clutch box issue --class <class> "<title>" --body <file>`. The person opens the printed link, reviews and edits the prefilled form, and submits it. clutch submits nothing. Ticket agents, triage, retro, Author, and harvest never prepare an upstream issue.

The link opens the form only for a GitHub account with access to the repository named in the installed package's Repository URL. Any other account gets GitHub's 404 page.
