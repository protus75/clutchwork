---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- training-triage-downstream-label

## Context
- docs/provider-roles-plan.md#1. Triage eval lens
- clutch/training.py
- clutch/docs/host-training.md#Evaluate a review route
- tests/unit/test_training_eval.py
- tests/unit/test_training_eval_scored_exit.py
- tests/unit/test_training_triage_downstream_label.py
- tests/unit/test_main_training_group.py::test_eval_bad_route

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- docs/how-clutch-works.md

## Goal / Why
Deliver release `0.9.0` roadmap row 250 (`training-eval-triage-lens`, `docs/provider-roles-plan.md` §1): add the `triage` lens to `clutch training eval` (`--route <tier>/triage`) so operators can replay held-out `triage` records through a candidate triage route and score verdict agreement (`author`, `tombstone`, `declined`) against recorded triage labels in the same report shape as the `review` lens.

Today `clutch training eval` hard-codes `--route TIER/review` and `evaluate(..., surface="review")` with `approve`/`snag`/`rma` verdicts, leaving no measurement harness for candidate triage routes. Adding the `triage` lens on top of `training-triage-downstream-label`'s downstream labels gives hosts the GO-baseline measurement required before routing triage to a local or tuned model.

## Boundary contract
### Training evaluation triage lens
- disposition: extend
- owner: clutch/training.py
- consumers: `clutch/__main__.py` (`clutch training eval`), `tests/unit/test_training_eval.py`, `tests/unit/test_training_eval_triage_lens.py`
- observable change: add `EVAL_SURFACES = ("review", "triage")` and extend `evaluate(records, llm, tier, surface="review")` to accept `surface="triage"` (failing closed with `ValueError` for any surface outside `EVAL_SURFACES`). For `surface="triage"`, skip records whose `label` is not `"merged"` or `"negative"` (so unresolved/in-flight `"neutral"` records are neither sent to `llm.call` nor counted in `total`) and skip records whose `messages[1]["content"]` does not parse (via `json.loads(unwrap_fence(...))`) to a dict with `"verdict"` in `("author", "tombstone", "declined")`. For each remaining record, call `llm.call(LLMRequest(surface="triage", rendered=record["messages"][0]["content"], tier=tier, effort="medium", subject=f"eval-{counts['total'] + 1}", worktree=None))`, parse `result.text` with `json.loads(unwrap_fence(...))`, count replies whose `"verdict"` is not in `("author", "tombstone", "declined")` as `unparsed`, count `(verdict == recorded_verdict) == (record["label"] == "merged")` as `agree`, and otherwise `disagree`, returning the same `dict(total, agree, disagree, unparsed, agreement)` shape for `report_eval`.
- compatibility: `surface` defaults to `"review"`, preserving all existing `evaluate(records, llm, tier)` callers and exact `review` lens scoring and `report_eval` output format.
- acceptance: unit tests cover `merged` and `negative` labels across all three triage verdicts (`author`, `tombstone`, `declined`), fenced JSON replies, unparsed/review-verdict replies, skipping `neutral` and malformed-recorded-verdict records without calling `llm`, and `ValueError` on unsupported surfaces.
- tests: `tests/unit/test_training_eval_triage_lens.py`, `tests/unit/test_training_eval.py`
- post-merge source of truth: clutch/training.py

### CLI training eval route selection, read-only triage loading, and documentation
- disposition: extend
- owner: clutch/__main__.py
- consumers: operators and automation invoking `clutch training eval`
- observable change: widen `training eval --route` choices to `[f"{tier}/{surface}" for tier in TIERS for surface in ("review", "triage")]`. In `handle_training`'s `eval` branch, split `tier, surface = args.route.split("/")`; when `surface == "triage"`, load read-only `ticket_states = training.ticket_states(default_db_path(env), checkout.fs.size, repo)` and `box_messages = Box(config.state_dir / BOX_DIR, checkout.fs).messages()` (passing `{}` and `()` without opening `state.duckdb` or Box when `surface == "review"`), call `training.render(..., kinds=(surface,), only=only, box_messages=box_messages, ticket_states=ticket_states)` and `training.evaluate((json.loads(line) for line in files[f"{surface}.jsonl"].splitlines()), llm, tier, surface=surface)`, print `training.report_eval(counts)`, and refuse with exit 2 (`f"no held-out {surface} record was scored"`, `f"run training export with --kinds {surface} and --holdout PCT, then pass its holdout.txt"`) when `counts["agree"] + counts["disagree"] == 0`. Update `training` / `training eval` CLI help, `clutch/docs/host-training.md`, `clutch/docs/host-running.md` (keeping the `training eval` row key), and `docs/how-clutch-works.md` (§2 `training eval` row) to document both `review` and `triage` lenses.
- compatibility: existing `--route <tier>/review` behavior, exit codes, stdout/stderr messages, and read-only contract (no journal, evidence, engine log, or `state.duckdb` writes) remain identical; invalid `--route` values are refused by argparse with exit 2.
- acceptance: unit tests exercise `clutch/__main__.py::main(["training", "eval", "--route", "<tier>/triage", "--holdout", ...])` end-to-end with `tmp_path` Box and `state.duckdb` fixtures (including authored-then-rejected downstream labels, neutral-only refusal, missing `"triage"` in holdout, read-only state verification, and no `state.duckdb` open on `review` routes), plus help and host-running verb table tests.
- tests: `tests/unit/test_training_eval_triage_lens.py`, `tests/unit/test_training_eval.py`, `tests/unit/test_training_eval_scored_exit.py`, `tests/unit/test_main_training_group.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`
- post-merge source of truth: clutch/__main__.py

## Scope in / Scope out
Scope in:
- `clutch/training.py`:
  - Define `EVAL_SURFACES = ("review", "triage")` and `_TRIAGE_VERDICTS = ("author", "tombstone", "declined")`.
  - Extend `evaluate(records, llm, tier, surface="review")`:
    - Raise `ValueError(f"unsupported eval surface: {surface}")` when `surface not in EVAL_SURFACES`.
    - Keep `surface == "review"` behavior unchanged.
    - For `surface == "triage"`: skip any record where `record.get("label") not in ("merged", "negative")`; parse `recorded_verdict` from `record["messages"][1]["content"]` via `json.loads(unwrap_fence(...))` and skip if not a dict with `verdict in _TRIAGE_VERDICTS`; call `llm.call(LLMRequest(surface="triage", rendered=record["messages"][0]["content"], tier=tier, effort="medium", subject=f"eval-{counts['total'] + 1}", worktree=None))`; parse `result.text` via `json.loads(unwrap_fence(...))`; increment `unparsed` when `verdict not in _TRIAGE_VERDICTS`, `agree` when `(verdict == recorded_verdict) == (record["label"] == "merged")`, else `disagree`.
- `clutch/__main__.py`:
  - Update `_parser()` for `training` and `training eval`: allow `--route` choices `[f"{tier}/{surface}" for tier in TIERS for surface in ("review", "triage")]`, update `help`, `description`, `epilog`, `summary`, `does`, `reads`, `exits`, and `examples` to cover both `review` and `triage` routes.
  - Update `handle_training()`'s `eval` branch to split `tier, surface = args.route.split("/")`, load `ticket_states` and `box_messages` only when `surface == "triage"`, pass `kinds=(surface,), only=only, box_messages=box_messages, ticket_states=ticket_states` to `training.render(...)`, pass `surface=surface` to `training.evaluate(...)` reading `files[f"{surface}.jsonl"]`, and parameterize the unscored refusal message by `surface`.
- `clutch/docs/host-training.md`:
  - Keep the `## Evaluate a review route` heading unchanged and update its body to document both `<tier>/review` and `<tier>/triage`, including triage verdict agreement (`author`, `tombstone`, `declined` matching recorded verdict on `merged` labels and differing on `negative` labels, skipping `neutral` records, and exiting 2 when no held-out record is scored).
- `clutch/docs/host-running.md`:
  - Update the `training eval` row description (keeping the 2-token key `` `training eval` `` unchanged for `tests/unit/test_host_running.py`) to describe both `review` and `triage` lenses.
- `docs/how-clutch-works.md`:
  - Update the §2 `training eval` verb table row to `` `training eval --route TIER/<review\|triage> --holdout FILE` `` and describe both lenses.
- `tests/unit/test_main_training_group.py`:
  - Update `test_eval_bad_route` to drop `"medium/triage"` (now a valid `<tier>/triage` route) and keep `"review"`, `"bogus/review"`, plus an unknown-surface case such as `"medium/bogus"`.
- `tests/unit/test_training_eval_triage_lens.py` (new unit test module; disk I/O strictly under `tmp_path`, no subprocesses or network):
  - Test `training.evaluate(..., surface="triage")` across `merged` and `negative` labels for `author`, `tombstone`, and `declined` verdicts, fenced JSON replies, unparsed replies (including invalid JSON, non-dict JSON, and review verdicts like `"approve"`/`"snag"`), skipping `neutral` and malformed-recorded-verdict records without invoking `llm`, `LLMRequest` fields (`surface="triage"`, `tier`, `effort="medium"`, `subject`, `worktree=None`), and `ValueError` on unsupported surfaces.
  - Test `clutch/__main__.py::main(["training", "eval", "--route", "<tier>/triage", "--holdout", ...])` end-to-end with `tmp_path` Box JSON files, `StateDB`-populated `state.duckdb` (verifying authored-then-rejected tickets score as `negative` and merged tickets score as `merged`), missing `"triage"` in holdout, neutral-only or unparsed-only refusal (exit 2 with triage recovery message and printed report), read-only invariant (no writes to `state_dir` or `state.duckdb`, session closed on success and refusal), and verifying `--route medium/review` does not call `training.ticket_states` or read Box messages.

Scope out:
- Editing `<!-- clutch:meta ... -->` headers in any doc or test file (engine-owned by `clutch/meta.py`; Check manages them).
- Changing `training.report_eval` output format or adding new CLI flags to `clutch training eval`.
- Adding eval lenses for other surfaces (`implement`, `diagnosis`, `ticket`, `conflict`) or the unadmitted `tier-router` (provider-roles plan row 6).
- Editing `clutch/box.py`, `clutch/triage.py`, `clutch/statedb.py`, `clutch/help.py`, `clutch/ui/app.js`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/training.py
- clutch/__main__.py
- clutch/docs/host-training.md
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- tests/unit/test_main_training_group.py
- tests/unit/test_training_eval_triage_lens.py

## Acceptance criteria
1. `training.evaluate(records, llm, tier, surface="triage")` sends `LLMRequest(surface="triage", rendered=prompt, tier=tier, effort="medium", subject=f"eval-{i}", worktree=None)` only for records with `label in ("merged", "negative")` and a valid recorded triage verdict (`author`, `tombstone`, `declined`), skipping `neutral` and malformed-recorded-verdict records without calling `llm` or incrementing `total`; for `label == "merged"`, a parsed reply agrees iff `verdict == recorded_verdict` (not for any other verdict), and for `label == "negative"`, a parsed reply agrees iff `verdict != recorded_verdict` (never when repeating the recorded verdict), including fenced JSON replies, checked by `./dev.py test tests/unit/test_training_eval_triage_lens.py`.
2. In `training.evaluate(..., surface="triage")`, replies that are invalid JSON, non-dict JSON, missing `"verdict"`, or carry non-triage verdicts (including review verdicts `"approve"`, `"snag"`, `"rma"`) increment `unparsed` (never `agree` or `disagree`, and remain in the `agreement` denominator); calling `training.evaluate(..., surface="unknown")` raises `ValueError` instead of silently falling back to `review`, checked by `./dev.py test tests/unit/test_training_eval_triage_lens.py`.
3. `clutch training eval --route <tier>/triage --holdout FILE` accepts every `<tier>/triage` for `tier in TIERS` (and `tests/unit/test_main_training_group.py::test_eval_bad_route` drops `"medium/triage"` while still rejecting `"review"`, `"bogus/review"`, and an unknown surface such as `"medium/bogus"`), loads read-only Box messages and `state.duckdb` ticket states (scoring an authored-then-rejected ticket as `negative` and a merged ticket as `merged`), replays held-out `triage` records when `"triage"` is in `holdout.txt`, prints `report_eval(counts)` to stdout with exit 0 when at least one record is scored, writes nothing to `state_dir` or `state.duckdb`, and closes the provider session; `--route <tier>/review` does not call `training.ticket_states` or read Box messages, checked by `./dev.py test tests/unit/test_main_training_group.py tests/unit/test_training_eval_triage_lens.py tests/unit/test_training_eval.py`.
4. When no held-out `triage` record is scored (e.g., `"triage"` absent from `holdout.txt`, all held-out triage records are `neutral`, or every reply is `unparsed`), `clutch training eval --route <tier>/triage --holdout FILE` prints the report to stdout, prints `clutch training: no held-out triage record was scored -- run training export with --kinds triage and --holdout PCT, then pass its holdout.txt` to stderr, and exits 2 (never 0), while `--route <tier>/review` keeps its existing `review` refusal message, checked by `./dev.py test tests/unit/test_training_eval_triage_lens.py tests/unit/test_training_eval_scored_exit.py`.
5. `clutch/__main__.py` CLI help, `clutch/docs/host-training.md`, `clutch/docs/host-running.md` (retaining the `training eval` row key), and `docs/how-clutch-works.md` (§2 `training eval` row) document both `review` and `triage` lenses, and all training, help, host-running, and engine-text tests pass, checked by `./dev.py test tests/unit/test_main_training_group.py tests/unit/test_training_eval_triage_lens.py tests/unit/test_training_eval.py tests/unit/test_training_eval_scored_exit.py tests/unit/test_training_triage_downstream_label.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_main_training_group.py tests/unit/test_training_eval_triage_lens.py tests/unit/test_training_eval.py tests/unit/test_training_eval_scored_exit.py tests/unit/test_training_triage_downstream_label.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Scoring `neutral` triage records as `merged` or sending them to `llm.call`, treating a repeated recorded verdict on a `negative` label as `agree`, accepting review verdicts as valid triage verdicts, opening `state.duckdb` read-write or writing anything to `state_dir` during `training eval`, breaking the `training eval` row key in `clutch/docs/host-running.md`, adding tests to any hot test file, unit tests reading or writing outside `tmp_path`, or modifying any file outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m
