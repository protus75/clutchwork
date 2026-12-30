---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- none

## Context
- clutch/docs/host-authoring.md#Keeping tickets apart
- tests/integration/test_authoring_document_test_rule.py
- tests/integration/test_repo_requisition_sonnet.py
- tests/integration/test_repository_config_valid.py
- tests/integration/test_git_fake_adoption.py
- tests/integration/test_shared_fakes_guard.py
- tests/git_fake.py::GitFake
- tests/config_fixture.py
- tests/unit/repro_invoice_tolerant_reader.py
- tests/unit/test_invoice_tolerant_reader.py
- tests/unit/test_box_policy_defaults_draft.py

## Goal / Why
Fix all four integration test failures currently red on `main` so `./dev.py test` passes cleanly and stops blocking Check and merge-regate across the queue:
1. `tests/integration/test_authoring_document_test_rule.py::test_guide_rejects_standing_document_content_tests` still asserts the removed phrase `"gate commands are valid"` after `remove-roadmap-phase-gates` changed the bullet in `clutch/docs/host-authoring.md` to `"roadmap parses"`.
2. `tests/integration/test_repo_requisition_sonnet.py::test_repository_routes` hardcodes `("implement", "codex", "gpt-6.1-sol")` against `config.yaml`, which now routes `implement` to `gpt-6.2-sol`. Following `config-tests-validate-not-pin`, `tests/integration/test_repository_config_valid.py` already validates `config.yaml` structure and routing without pinning specific model versions, so this redundant value-pinning test should be removed.
3. `tests/integration/test_git_fake_adoption.py::test_git_fake_adoption` flags `tests/unit/repro_invoice_tolerant_reader.py` and `tests/unit/test_invoice_tolerant_reader.py` for using `git=SimpleNamespace(...)` instead of the shared `GitFake` from `tests/git_fake.py`.
4. `tests/integration/test_shared_fakes_guard.py::test_shared_fakes_guard` flags `tests/unit/test_box_policy_defaults_draft.py` for defining an inline `config.yaml` string instead of using `build_config` from `tests/config_fixture.py`.

## Boundary contract
none
- reason: Tests encoding existing contracts only; no production code, CLI, config schema, or shared fake interface changes.

## Scope in / Scope out
In:
- `tests/integration/test_authoring_document_test_rule.py`: replace `"gate commands are valid"` with `"roadmap parses"` in `test_guide_rejects_standing_document_content_tests` so the assertion matches the current `"standing test"` bullet in the host authoring guide under `## Keeping tickets apart`.
- `tests/integration/test_repo_requisition_sonnet.py`: delete the file (superseded by `tests/integration/test_repository_config_valid.py`, which validates `config.yaml` without pinning model versions).
- `tests/unit/repro_invoice_tolerant_reader.py`: replace `git=SimpleNamespace(_run=AsyncMock(return_value=json.dumps(invoice)))` with `git=GitFake(_run=json.dumps(invoice))` imported from `tests.git_fake`, and remove the unused `AsyncMock` import.
- `tests/unit/test_invoice_tolerant_reader.py`: replace `git=SimpleNamespace(_run=AsyncMock(return_value=future), merge_base=AsyncMock(return_value=commit))` with `git=GitFake(_run=future, merge_base=commit)` imported from `tests.git_fake`, and remove the unused `AsyncMock` import.
- `tests/unit/test_box_policy_defaults_draft.py`: build the test `config.yaml` using `build_config` from `tests.config_fixture` (and `amend_config` or appending `box_policy: {failure_report: confirmed}\n` for the override check) instead of an inline YAML string containing `schema_version:` and `routing:`.

Out:
- Do not modify the host authoring guide, `config.yaml`, `tests/git_fake.py`, `tests/config_fixture.py`, `tests/integration/test_git_fake_adoption.py`, `tests/integration/test_shared_fakes_guard.py`, or any `clutch/` production module.
- Do not add exemptions to `EXCLUDED` in `tests/integration/test_git_fake_adoption.py` or `CONFIG_EXEMPT` in `tests/integration/test_shared_fakes_guard.py`.

## Scope fence
- tests/integration/test_authoring_document_test_rule.py
- tests/integration/test_repo_requisition_sonnet.py
- tests/unit/repro_invoice_tolerant_reader.py
- tests/unit/test_invoice_tolerant_reader.py
- tests/unit/test_box_policy_defaults_draft.py

## Acceptance criteria
1. `tests/integration/test_authoring_document_test_rule.py::test_guide_rejects_standing_document_content_tests` asserts `"roadmap parses"` (not `"gate commands are valid"`) in the `"standing test"` bullet of `clutch/docs/host-authoring.md` and passes, rather than failing with `AssertionError`, checked by `./dev.py test tests/integration/test_authoring_document_test_rule.py`.
2. `tests/integration/test_repo_requisition_sonnet.py` is deleted and `tests/integration/test_repository_config_valid.py` passes, rather than leaving a brittle model-pinning test against `config.yaml`, checked by `./dev.py test tests/integration/test_repository_config_valid.py` and `uv run python -c "from pathlib import Path; assert not Path('tests/integration/test_repo_requisition_sonnet.py').exists()"`.
3. `tests/unit/repro_invoice_tolerant_reader.py` and `tests/unit/test_invoice_tolerant_reader.py` use `GitFake` from `tests.git_fake` (not `git=SimpleNamespace(...)`), so `test_git_fake_adoption` passes, all tests in `test_invoice_tolerant_reader.py` pass, and the reproducer prints `{"regression_result": "pass"}` and exits 0, checked by `./dev.py test tests/integration/test_git_fake_adoption.py tests/unit/test_invoice_tolerant_reader.py` and `uv run python tests/unit/repro_invoice_tolerant_reader.py`.
4. `tests/unit/test_box_policy_defaults_draft.py` builds its config with `tests/config_fixture.py::build_config` (not an inline `schema_version:`/`routing:` string), so `test_shared_fakes_guard` and `test_box_policy_defaults_draft.py` both pass without adding any exemption, checked by `./dev.py test tests/integration/test_shared_fakes_guard.py tests/unit/test_box_policy_defaults_draft.py`.
5. The full unit and integration test suites pass cleanly with zero failures, checked by `./dev.py test`.

## Verification
```
./dev.py test tests/integration/test_authoring_document_test_rule.py tests/integration/test_repository_config_valid.py tests/integration/test_git_fake_adoption.py tests/integration/test_shared_fakes_guard.py tests/unit/test_invoice_tolerant_reader.py tests/unit/test_box_policy_defaults_draft.py
uv run python tests/unit/repro_invoice_tolerant_reader.py
uv run python -c "from pathlib import Path; assert not Path('tests/integration/test_repo_requisition_sonnet.py').exists()"
```

## Definition of rejected
- Any exemption is added to `tests/integration/test_git_fake_adoption.py` or `tests/integration/test_shared_fakes_guard.py` instead of migrating the offending unit test files.
- `tests/integration/test_repo_requisition_sonnet.py` is updated with new hardcoded model names instead of deleted.
- Any unit test in `tests/unit/test_invoice_tolerant_reader.py` or `tests/unit/test_box_policy_defaults_draft.py` reads or writes outside `tmp_path`, weakens existing assertions, or drops coverage of its cases.

## Time budget
- expected: 5m
- stuck: 10m
