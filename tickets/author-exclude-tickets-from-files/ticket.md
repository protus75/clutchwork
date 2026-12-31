---
state: confirmed
source: human
priority: P0
kind: bug
agent_tier: medium
agent_effort: medium
---

## Depends on
none

## Context
- clutch/author.py::author
- clutch/specs/__init__.py::RENDER_BOUND_CHARS
- clutch/specs/__init__.py::render
- tests/unit/test_author_calibration.py::test_author_prompt_carries_the_latest_table
- tests/regress_triage_bound_prompt_history.py

## Goal / Why
At `2026-12-31T14:03:59Z` (`evidence/engine-log-author-render-over-bound.jsonl`, during `clutch box triage` on `box-001237-517af078`), `stage_start stem=author surface=author` failed immediately with `RenderOverBound` (`rendered prompt is 404381 characters, over the bound 400000`), crashing and stopping `clutch engine serve`.

Root cause: `clutch/author.py::author` builds `files = "\n".join(tracked)` from all `git ls-files` paths. On this repository (`1033` merged tickets), `git ls-files` returns 8,421 paths totaling 372,369 characters, of which 7,023 paths (321,026 characters) are under `tickets/`. Excluding `tickets/` reduces `files` to 1,398 paths (51,343 characters). Author already receives open tickets separately in `{{open_tickets}}` and never fences `tickets/` files in `Scope in:`.

After this change, `clutch/author.py::author` excludes paths starting with `tickets/` when building the `files` prompt input, while still using the full `tracked` list for `proposed_spec_paths` and `roadmap.plan` checks.

## Boundary contract
### Author prompt file listing
- disposition: extend
- owner: clutch/author.py
- consumers: `clutch/author.py::author`, `clutch/specs/__init__.py::render`
- observable change: `clutch/author.py::author` filters `tracked` with `not path.startswith("tickets/")` when constructing the `files` prompt input passed to `render(spec, ...)`, while retaining the full unfiltered `tracked` list for `message.proposed_spec_paths` and `roadmap.plan` tracking checks.
- compatibility: Restores Author prompt rendering under `RENDER_BOUND_CHARS` on repositories with large `tickets/` histories; non-`tickets/` tracked paths (including paths like `tickets_helper.py` that do not begin with `tickets/`) render identically; `proposed_spec_paths` and `roadmap.plan` checks remain unchanged; `clutch/specs/author.md` and `AuthorReply` are unchanged.
- acceptance: Rendering the Author prompt with thousands of tracked `tickets/` paths stays within `RENDER_BOUND_CHARS`, omits all `tickets/` paths from `files` while preserving non-`tickets/` paths, and keeps `proposed_spec_paths` and `roadmap.plan` checks against the full `tracked` list.
- tests: `tests/unit/test_author_files_filter.py`, `tests/regress_author_exclude_tickets_from_files.py`
- post-merge source of truth: `clutch/author.py`

## Scope in / Scope out
- In: `clutch/author.py`:
  - In `author`, construct `files` as `"\n".join(path for path in tracked if not path.startswith("tickets/"))` instead of `"\n".join(tracked)`.
  - Keep `tracked` unmodified before `files` is built so `message.proposed_spec_paths` (`retro_finding`) and `roadmap.plan` membership checks still run against the full `tracked` list.
- In: new `tests/unit/test_author_files_filter.py`:
  - Unit tests using fakes and `tmp_path` only (never reading repo files from disk, spawning subprocesses, or opening sockets).
  - Cover:
    1. `files` passed to `render` omits paths starting with `tickets/` (such as `tickets/old-stem/ticket.md`, `tickets/old-stem/evidence/log.txt`, and `tickets/decisions/declined-box-1.md`) while preserving non-`tickets/` paths in order, including a path whose name starts with `tickets` without a slash (e.g., `tickets_helper.py`).
    2. `message.proposed_spec_paths` (`retro_finding`) and `roadmap.plan` checks still consult the full `tracked` list (e.g., a tracked `roadmap.plan` path under `tickets/` is not rejected as untracked, and `proposed_spec_paths` still validates against `tracked`).
    3. With thousands of tracked `tickets/` paths that would exceed `RENDER_BOUND_CHARS` when unfiltered, real `clutch.specs.render` with an inline author-shaped spec succeeds within `RENDER_BOUND_CHARS` instead of raising `RenderOverBound`.
- In: new `tests/regress_author_exclude_tickets_from_files.py`:
  - Carried regression reproducer. Adds the repo root to `sys.path`, loads the Author prompt spec via `load_spec((SPECS_DIR / "author.md").read_text())`, supplies a synthetic `ls_files` list containing thousands of `tickets/` paths (exceeding `RENDER_BOUND_CHARS` when unfiltered) alongside normal repo paths, and calls `asyncio.run(author.author(...))` with a fake `driver.run` that invokes `stage.render(None, [])` (using real `clutch.specs.render`) and stops cleanly.
  - Prints `{"regression_result": "pass"}` and exits 0 when `stage.render(None, [])` succeeds and returns a non-empty prompt with `len(rendered) <= RENDER_BOUND_CHARS`.
  - Prints `{"regression_result": "defect"}` and exits 1 when `stage.render(None, [])` raises `RenderOverBound`.
  - Prints traceback to `sys.stderr`, prints `{"regression_result": "error"}` and exits 2 on any other exception or unexpected outcome.
- Out: `clutch/specs/author.md` (no prompt spec edits or version bump); `RENDER_BOUND_CHARS` in `clutch/specs/__init__.py`; existing test files (`tests/unit/test_author.py`, `tests/integration/test_stages.py`, etc.); `tickets/` files; `open_tickets`, `neighbors`, or `context_suggest` formatting.

## Scope fence
- clutch/author.py
- tests/unit/test_author_files_filter.py
- tests/regress_author_exclude_tickets_from_files.py

## Acceptance criteria
1. `uv run python tests/regress_author_exclude_tickets_from_files.py` prints `{"regression_result": "pass"}` and exits 0 on the branch head; on the merge base it prints `{"regression_result": "defect"}` and exits 1 (not `pass`) when `author` raises `RenderOverBound` on a large `tickets/` listing, and prints `{"regression_result": "error"}` and exits 2 on unexpected failures.
2. `./dev.py test tests/unit/test_author_files_filter.py` exits 0, proving that:
   - `files` passed to `render` omits every `tickets/...` path while preserving non-`tickets/` paths including `tickets_helper.py` (ruling out leaving `tickets/` paths in `files` or over-filtering by `"tickets"` without the trailing slash);
   - `proposed_spec_paths` and `roadmap.plan` checks still consult the full `tracked` list (ruling out filtering `tracked` before those checks);
   - rendering with thousands of tracked `tickets/` paths stays within `RENDER_BOUND_CHARS` via real `clutch.specs.render` (ruling out `RenderOverBound`).
3. `./dev.py test tests/unit/test_author.py` exits 0, proving existing Author unit behavior is preserved.

## Verification
```
uv run python tests/regress_author_exclude_tickets_from_files.py
./dev.py test tests/unit/test_author_files_filter.py tests/unit/test_author.py
```

## Definition of rejected
Reject the branch if any of the following holds:
- `clutch/specs/author.md` or `RENDER_BOUND_CHARS` is modified;
- `tracked` is filtered before `proposed_spec_paths` or `roadmap.plan` checks;
- paths starting with `tickets` without a trailing slash (such as `tickets_helper.py`) are excluded from `files`;
- `tests/unit/test_author_files_filter.py` reads repo files from disk, spawns a subprocess, or opens a network connection;
- `tests/regress_author_exclude_tickets_from_files.py` prints `pass` on the merge base.

## Time budget
- expected: 10m
- stuck: 20m

## Regression
```
uv run python tests/regress_author_exclude_tickets_from_files.py
```
- carries: tests/regress_author_exclude_tickets_from_files.py
