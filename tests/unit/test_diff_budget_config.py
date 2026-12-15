"""Host diff budgets retain the engine default and reach the mechanical gate."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the configured review diff budget keeps the engine default, rejects zero or negative values, reaches the diff-budget gate through gathered evidence, and is enforced at its exact boundary.
# relates: [clutch/config.py, clutch/stages.py, tests/git_fake.py]
# owner: engine
# verified: 448f6e4f
# hash: c430adbd3cb8a7b89eae07385dc83fc2e9f6ece3a6ebb68971b0c75cd0679aba

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from clutch import stages
from clutch.config import DIFF_BUDGET_INSERTED, Config, Review
from tests.git_fake import GitFake


def test_review_default():
    # Rules out an independently changed Review default.
    assert Review().diff_budget_inserted == DIFF_BUDGET_INSERTED


def test_evidence_default():
    item = stages.Evidence(stem="work", head_sha="head", claimed="ok", scope_fence=[], changed_files=[], inserted_lines=17, verification=[], run_record=None)
    # Rules out a missing or independently changed Evidence default.
    assert item.diff_budget == DIFF_BUDGET_INSERTED


@pytest.mark.parametrize("budget", [37, DIFF_BUDGET_INSERTED + 23])
def test_gate_uses_explicit_budget(tmp_path, budget):
    item = stages.Evidence(stem="work", head_sha="head", claimed="ok", scope_fence=[], changed_files=[], inserted_lines=budget, diff_budget=budget, verification=[], run_record=None)
    gate = stages.DiffBudgetGate()
    # Rules out a strict-less-than boundary or using the engine cap for a larger budget.
    assert gate.check(item, tmp_path).verdict == "pass"
    report = gate.check(item.model_copy(update={"inserted_lines": budget + 1}), tmp_path)
    # Rules out accepting over-budget evidence, including using the engine cap for a smaller budget.
    assert report.verdict == "fail"
    # Rules out a diagnostic that still reports the engine cap or the wrong inserted count.
    assert report.findings[0].message == f"diff is {budget + 1} inserted lines, over the budget of {budget} lines"


@pytest.mark.parametrize("budget", [0, -1])
def test_review_refuses_nonpositive_budget(budget):
    # Rules out an unconstrained int (or zero meaning unlimited).
    with pytest.raises(ValidationError, match="diff_budget_inserted"):
        Review(diff_budget_inserted=budget)


def test_gather_copies_configured_budget(tmp_path, monkeypatch):
    budget = DIFF_BUDGET_INSERTED + 41
    config = Config.model_validate(
        {
            "schema_version": 1,
            "state_dir": ".clutch",
            "providers": [{"name": "codex", "kind": "cli", "package": "@openai/codex", "models_by_tier": dict.fromkeys(["low", "medium", "high", "max"], "model"), "limits": {"concurrency": 1}}],
            "routing": [{"tier": "medium", "surface": "review", "candidates": [{"provider": "codex"}]}],
            "review": {"diff_budget_inserted": budget},
            "merge": {},
            "engine_plane_safety_inventory": [],
        },
        context={"base": tmp_path},
    )
    monkeypatch.setattr(Path, "is_file", lambda path: False)
    monkeypatch.setattr(stages, "committed_core", AsyncMock(return_value={}))
    ctx = SimpleNamespace(repo=tmp_path, worktree=lambda stem: tmp_path, config=config, git=GitFake(rev_parse="head", diff="+one\n"))
    ticket = SimpleNamespace(stem="work", scope_fence=[], frontmatter=SimpleNamespace(kind="feature"))
    item = asyncio.run(stages.gather_safety_evidence(ctx, ticket, "ok"))
    # Rules out dropping the host value and silently retaining Evidence's default.
    assert item.diff_budget == budget
