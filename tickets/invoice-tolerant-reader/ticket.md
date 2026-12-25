---
state: confirmed
source: human
priority: P1
kind: bug
---

## Depends on
- none

## Context
- clutch/stages.py::Invoice
- clutch/stages.py::read_review
- clutch/stages.py::_prior_findings
- clutch/gates.py::GateReport
- clutch/retro.py::production_evidence
- clutch/stats.py::collect_stats
- clutch/triage.py::_passed_surfaces
- tests/unit/test_mcp_tools.py

## Goal / Why
Make persisted `checks.json` readers tolerate unknown fields emitted by newer `clutch` versions while keeping `Invoice` and `GateReport` writes strict (`extra="forbid"`).

When commit `b065cc0f8` (`gate-report-duration`) added optional `duration_s` to `GateReport`, an older `clutch` install running `clutch view status` in host repo `scribe` crashed in `clutch/retro.py::production_evidence` with `ValidationError: extra_forbidden` on `reports.*.duration_s` (see `evidence/invoice-duration-s-extra-forbidden.md`). Because `Invoice` and `GateReport` validate persisted `checks.json` files with `extra="forbid"`, any future optional field added to `Invoice`, `GateReport`, or their nested models breaks older `clutch` installs across `clutch view status`, `clutch view stats`, triage, and re-entry prior-findings loading. Evidence records already follow "writers are strict, readers are tolerant"; `checks.json` readers need the same split.

## Boundary contract
### Check invoice persistence (`Invoice` / `read_invoice`)
- disposition: extend
- owner: clutch/stages.py
- consumers: `clutch/retro.py::production_evidence`, `clutch/stats.py::collect_stats`, `clutch/triage.py::_passed_surfaces`, `clutch/stages.py::_prior_findings`
- observable change: Add `read_invoice(text: str) -> Invoice` in `clutch/stages.py` calling `Invoice.model_validate_json(text, extra="ignore")` and switch all four persisted `checks.json` readers to call `read_invoice`. Direct construction and validation of `Invoice` and `GateReport` (including `Invoice(...)`, `GateReport(...)`, and `Invoice.model_validate_json(text)` without `extra="ignore"`) remain strict (`extra="forbid"`).
- compatibility: All existing valid `checks.json` files continue to parse identically; `checks.json` files carrying unknown extra fields at top level, on `reports[*]`, or on nested models (`Finding`, `BugEvidence`, `TestTiming`, `TestCoverage`, `SeedReview`, `CommandResult`) now parse instead of raising `extra_forbidden`. Missing required fields, invalid JSON, and wrong field types still raise `ValidationError`.
- acceptance: `read_invoice` and all four production readers parse a `checks.json` payload with unknown top-level and nested report fields without error; `Invoice(...)`, `GateReport(...)`, and direct `Invoice.model_validate_json(...)` still reject unknown fields with `extra_forbidden`; `read_invoice` still rejects malformed JSON, missing required fields, and wrong types.
- tests: Unit tests in `tests/unit/test_invoice_tolerant_reader.py` and updated monkeypatch in `tests/unit/test_mcp_tools.py`.
- post-merge source of truth: `clutch/stages.py`

## Scope in / Scope out
### Scope in
- Add `read_invoice(text: str) -> Invoice` in `clutch/stages.py` (next to `read_review`) that parses persisted `checks.json` via `Invoice.model_validate_json(text, extra="ignore")`.
- Update the four persisted `checks.json` readers to call `read_invoice`:
  - `clutch/retro.py::production_evidence`
  - `clutch/stats.py::collect_stats`
  - `clutch/triage.py::_passed_surfaces`
  - `clutch/stages.py::_prior_findings`
- Update `tests/unit/test_mcp_tools.py` where `collect_stats` is tested with `monkeypatch.setattr(Invoice, "model_validate_json", ...)` so it patches `clutch.stages.read_invoice` instead.
- Add `tests/unit/test_invoice_tolerant_reader.py` covering `read_invoice`, strict write preservation on `Invoice` and `GateReport`, invalid-input rejection, and all four production readers (`production_evidence`, `collect_stats`, `_passed_surfaces`, `_prior_findings`) using in-memory fakes and `tmp_path`.
- Add `tests/unit/repro_invoice_tolerant_reader.py` speaking the `regression_result` JSON protocol by calling `clutch.retro.production_evidence` on a valid `Invoice` JSON payload extended with unknown future fields on top-level `Invoice` and `reports[0]` (not `duration_s`, which is already on `main`).

### Scope out
- Changing `model_config` (`extra="forbid"`, `strict=True`, `frozen=True`) on `Invoice`, `GateReport`, `StrictModel`, `FrozenModel`, or any other model.
- Changing readers for other persisted artifacts (`review.md`, `harvest.json`, `ReviewBaselineReport`, evidence records).
- Changing `tests/harness/` or `tests/integration/` files.

## Scope fence
- clutch/stages.py
- clutch/retro.py
- clutch/stats.py
- clutch/triage.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_invoice_tolerant_reader.py
- tests/unit/repro_invoice_tolerant_reader.py

## Acceptance criteria
1. `read_invoice` in `clutch/stages.py` parses a persisted `checks.json` JSON string containing unknown extra fields on top-level `Invoice`, on `reports[*]`, and on nested models (`Finding`, `TestTiming`, `SeedReview`, `CommandResult`) and returns the `Invoice` with all known fields intact, rather than raising `ValidationError` (`extra_forbidden`), checked by `./dev.py test tests/unit/test_invoice_tolerant_reader.py`.
2. `read_invoice` still raises `ValidationError` on invalid JSON, a missing required field (such as `stem`), or a wrong type for a known field (such as a string for `inserted_lines`), rather than silently accepting corrupt invoices, checked by `./dev.py test tests/unit/test_invoice_tolerant_reader.py`.
3. Strict writes are preserved: `Invoice(...)`, `GateReport(...)`, and direct `Invoice.model_validate_json(...)` without `extra="ignore"` still raise `ValidationError` with `extra_forbidden` on unknown fields, rather than silently dropping typos at write time, checked by `./dev.py test tests/unit/test_invoice_tolerant_reader.py`.
4. All four persisted `checks.json` readers (`clutch.retro.production_evidence`, `clutch.stats.collect_stats`, `clutch.triage._passed_surfaces`, and `clutch.stages._prior_findings`) succeed on a `checks.json` payload containing unknown extra fields on `Invoice` and `reports[0]` and return the expected observations/checks/surfaces/findings, rather than raising `ValidationError`, checked by `./dev.py test tests/unit/test_invoice_tolerant_reader.py`.
5. The existing MCP/stats unit test suite passes with the updated `read_invoice` patch in `tests/unit/test_mcp_tools.py`, checked by `./dev.py test tests/unit/test_mcp_tools.py`.
6. The regression reproducer `tests/unit/repro_invoice_tolerant_reader.py` prints `{"regression_result": "pass"}` and exits 0 on the branch head, and prints `{"regression_result": "defect"}` with non-zero exit when run against the merge base, checked by `uv run python tests/unit/repro_invoice_tolerant_reader.py`.

## Verification
```
./dev.py test tests/unit/test_invoice_tolerant_reader.py tests/unit/test_mcp_tools.py tests/unit/test_gate_report_duration.py
```

## Definition of rejected
- `Invoice` or `GateReport` relaxes `model_config` (`extra="forbid"`) so direct writes stop rejecting unknown fields.
- Any of the four persisted `checks.json` readers (`retro.production_evidence`, `stats.collect_stats`, `triage._passed_surfaces`, `stages._prior_findings`) still calls `Invoice.model_validate_json` directly without tolerant reading.
- Any unit test in `tests/unit/test_invoice_tolerant_reader.py` reads or writes outside `tmp_path` or spawns a subprocess.

## Time budget
- expected: 8m
- stuck: 16m

## Regression
```
uv run python tests/unit/repro_invoice_tolerant_reader.py
```
- carries: tests/unit/repro_invoice_tolerant_reader.py
