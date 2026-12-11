---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
- none

## Context
- clutch/config.py::Review
- clutch/config.py::AutofixCommand
- clutch/tickets.py::lint_tickets
- clutch/tickets.py::intake
- clutch/tickets.py::_intake_plan_stem
- clutch/docs/host-contract.md#Complete field inventory
- clutch/docs/host-authoring.md#Workflow

## Goal / Why
`clutch ticket lint` and ticket `intake` currently validate only the ClutchWork ticket schema and built-in lint rules; they accept non-ASCII bytes or other host-forbidden content in `tickets/<stem>/ticket.md`. In host repositories with a repo-wide hygiene check (such as `scripts/check_ascii.py`), those tickets land on `main` at intake and immediately trigger `base_red` failures for subsequent runs.

Allow hosts to declare fast hygiene checks under `review.ticket_lint` in `config.yaml` (list of `{code, argv}` entries, default empty) that run against `tickets/<stem>/ticket.md` during both `clutch ticket lint` and `intake` before a ticket is committed to `main`.

## Boundary contract
### Config schema (`review.ticket_lint`)
- disposition: extend
- owner: clutch/config.py
- consumers: clutch/tickets.py, clutch/serve.py, clutch/drain.py, clutch/runner.py, clutch/__main__.py, clutch/docs/host-contract.md
- observable change: add `TicketLintCheck(StrictModel)` with required `code: str` (non-blank) and `argv: Argv`, and add `ticket_lint: list[TicketLintCheck] = []` to `Review` in `clutch/config.py`.
- compatibility: `review.ticket_lint` defaults to `[]`; existing `config.yaml` files remain valid with no behavior change.
- acceptance: `load_config` accepts valid `review.ticket_lint` entries, defaults `review.ticket_lint` to `[]` when omitted, and refuses malformed entries (blank `code`, empty `argv`, or non-list `argv`).
- tests: unit tests in `tests/unit/test_ticket_lint_host_hygiene.py`.
- post-merge source of truth: clutch/config.py

### Ticket lint and intake hygiene checks
- disposition: extend
- owner: clutch/tickets.py
- consumers: clutch/__main__.py (`clutch ticket lint`, `clutch ticket confirm`), clutch/mcp.py (`clutch_ticket_lint`), clutch/serve.py, clutch/drain.py, clutch/runner.py
- observable change: add `run_ticket_lint_checks(repo, rel_path, checks, *, exec_, env)` and `ticket_lint_kwargs(checkout)` in `clutch/tickets.py`. For each `TicketLintCheck`, invoke `[...entry.argv, rel_path]` with `cwd=repo` through the `exec_` seam (never `shell=True`, never bare `subprocess`) with `child_env(env, config)` and a bounded timeout; exit code 0 passes, while any non-zero exit code or execution error returns a `Finding(code=entry.code, path=rel_path, message=..., paved_road=...)`. `lint_tickets` runs configured `checkout.config.review.ticket_lint` checks on each valid non-settled ticket (and returns exit code 1 with findings on failure). `intake` accepts optional keyword-only `ticket_lint=()`, `exec_=None`, `env=None`, `hygiene_fn=None`, runs configured checks on each valid non-settled pending ticket before committing it to `main`, and refuses the stem (leaving it uncommitted on disk) when any check fails. Production `intake` callers pass `**tickets.ticket_lint_kwargs(checkout)` so unconfigured checkouts preserve the exact existing call shape.
- compatibility: when `review.ticket_lint` is empty (default), neither `lint_tickets` nor `intake` spawns any subprocess and existing `intake(repo, git, journal, fs, stems=...)` callers and test doubles remain unchanged.
- acceptance: a failing `review.ticket_lint` check causes `clutch ticket lint` to report the finding with exit code 1 and causes `intake` to refuse the ticket without committing it to `main`; a passing check allows both to succeed.
- tests: unit tests in `tests/unit/test_ticket_lint_host_hygiene.py`.
- post-merge source of truth: clutch/tickets.py

## Scope in / Scope out
Scope in:
- `clutch/config.py`:
  - Add `TicketLintCheck(StrictModel)` with `code: NonBlank` (or validated non-blank `str`) and `argv: Argv`.
  - Add `ticket_lint: list[TicketLintCheck] = []` to `Review`.
- `clutch/tickets.py`:
  - Add `run_ticket_lint_checks(repo, rel_path, checks, *, exec_, env)` executing `[...entry.argv, rel_path]` via `exec_` with `cwd=repo` and a bounded timeout (e.g. 30s), returning a `Finding` with `code=entry.code`, `path=rel_path`, concise output excerpt, and paved road on non-zero exit or spawn/timeout error.
  - Add `ticket_lint_kwargs(checkout)` returning `{}` when `checkout.config.review.ticket_lint` is empty (or `config` is absent on minimal test doubles) and `{"ticket_lint": ..., "exec_": ..., "env": child_env(checkout.env, checkout.config)}` when nonempty.
  - Wire `run_ticket_lint_checks` (with an injectable `hygiene_fn` parameter for unit tests) into `lint_tickets` so configured checks run on each valid ticket and findings fail lint with exit code 1.
  - Wire optional keyword-only `ticket_lint=()`, `exec_=None`, `env=None`, `hygiene_fn=None` into `intake` so configured checks run on each valid non-settled pending ticket before `git._commit`; failing checks record the findings in `refused[stem]` and leave the ticket uncommitted.
- `clutch/serve.py`, `clutch/drain.py`, `clutch/runner.py`, `clutch/__main__.py`:
  - Pass `**tickets.ticket_lint_kwargs(checkout)` (or `self.c` / `c`) at every production `intake(...)` call site.
- `clutch/docs/host-contract.md`:
  - Document `ticket_lint: []` under `Review` defaults and add the `TicketLintCheck` schema block (`required: [code, argv]`, `defaults: {}`) noting that each command receives the repo-relative `tickets/<stem>/ticket.md` path as its final argument and runs during `clutch ticket lint` and ticket intake.
- `clutch/docs/host-authoring.md`:
  - In `## Workflow` step 2, note that `clutch ticket lint` and intake also run any host-configured `review.ticket_lint` checks against `tickets/<stem>/ticket.md`.
- `tests/unit/test_ticket_lint_host_hygiene.py`:
  - New unit test file using `tmp_path` and fake `exec_`/git/journal seams covering: (a) `Review.ticket_lint` config parsing, default `[]`, and validation errors; (b) `run_ticket_lint_checks` passing (exit 0), failing (non-zero exit), and erroring (exec exception/timeout) without real subprocesses; (c) `lint_tickets` reporting host hygiene findings with exit code 1 and passing with exit code 0; (d) `intake` refusing a ticket whose host hygiene check fails (no git commit) and committing when it passes; (e) `ticket_lint_kwargs` returning `{}` when unconfigured and populated kwargs when configured.

Scope out:
- Do not add a hardcoded built-in ASCII-only rule to `clutch/tickets.py` (keep hygiene host-configurable via `review.ticket_lint`).
- Do not modify `review.mechanical` or `review.autofix` behavior.
- Do not modify `clutch/requisition.py` or `clutch/author.py`.
- Do not add tests to existing hot integration test files.

## Scope fence
- clutch/config.py
- clutch/tickets.py
- clutch/serve.py
- clutch/drain.py
- clutch/runner.py
- clutch/__main__.py
- clutch/docs/host-contract.md
- clutch/docs/host-authoring.md
- tests/unit/test_ticket_lint_host_hygiene.py

## Acceptance criteria
1. `config.yaml` accepts `review.ticket_lint` as a list of `{code, argv}` entries, defaults it to `[]` when omitted, and rejects blank `code` or empty `argv` (checked by `./dev.py test tests/unit/test_ticket_lint_host_hygiene.py`).
2. `run_ticket_lint_checks` invokes `[...entry.argv, "tickets/<stem>/ticket.md"]` through the `exec_` seam with `cwd=repo`, returns `[]` on exit 0, and returns a `Finding` with `code=entry.code` and `path="tickets/<stem>/ticket.md"` rather than `[]` on non-zero exit or execution error (checked by `./dev.py test tests/unit/test_ticket_lint_host_hygiene.py`).
3. `lint_tickets` runs configured `review.ticket_lint` checks and returns `exit_code == 1` with the finding in `findings` when a check fails, rather than `exit_code == 0` (checked by `./dev.py test tests/unit/test_ticket_lint_host_hygiene.py`).
4. `intake` runs configured `review.ticket_lint` checks on pending non-settled tickets before committing, refuses the stem in `IntakeResult.refused` with no git commit when a check fails, and commits the stem when all checks pass (checked by `./dev.py test tests/unit/test_ticket_lint_host_hygiene.py`).
5. Existing intake, drain, serve, and config unit tests remain green when `review.ticket_lint` is unconfigured (checked by `./dev.py test tests/unit/test_intake_plan.py tests/unit/test_drain_report_intake.py tests/unit/test_config_fixture.py`).
6. `clutch/docs/host-contract.md` documents `review.ticket_lint` and `TicketLintCheck`, and `clutch/docs/host-authoring.md` documents host-configured `review.ticket_lint` checks under `## Workflow` (checked in review of `clutch/docs/host-contract.md` and `clutch/docs/host-authoring.md`).

## Verification
```
./dev.py test tests/unit/test_ticket_lint_host_hygiene.py tests/unit/test_intake_plan.py tests/unit/test_drain_report_intake.py tests/unit/test_config_fixture.py
```

## Definition of rejected
- Host hygiene checks run through `shell=True` or bare `subprocess` instead of the injectable `exec_` seam.
- A failing `review.ticket_lint` check still allows `intake` to commit `tickets/<stem>/ticket.md` to `main`.
- Passing `review.ticket_lint` breaks existing unconfigured `intake` callers or test doubles.
- Any unit test under `tests/unit/` spawns a real subprocess, reads a repo file directly, or touches the network.

## Time budget
- expected: 20m
- stuck: 40m
