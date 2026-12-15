# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the repository config.yaml routes each tier and surface to the expected provider and model: codex gpt-6.1-sol for implement, and Claude models for author, review and requisition_review.
# relates: [clutch/config.py, clutch/providers.py]
# owner: engine
# verified: bebc26dd
# hash: 64759a40708aa6ccabd04eeb4a93194572ff7ebf20b8594a7f7cf762ff982ac1
from pathlib import Path

import pytest

from clutch.config import load_config
from clutch.providers import resolve


@pytest.mark.parametrize(
    ("tier", "surface", "provider", "model"),
    [(tier, "implement", "codex", "gpt-6.1-sol") for tier in ("low", "medium", "high", "max")]
    + [
        (tier, surface, "claude", model)
        for surface, models in (
            ("author", ("claude-sonnet-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5-5")),
            ("review", ("claude-opus-5-5",) * 4),
            ("requisition_review", ("claude-sonnet-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5-5")),
        )
        for tier, model in zip(("low", "medium", "high", "max"), models, strict=True)
    ],
)
def test_repository_routes(tier, surface, provider, model):
    root = Path(__file__).resolve().parents[2]
    served = resolve(load_config(root / "config.yaml", cwd=root), tier, surface)
    assert (served.provider.name, served.model) == (provider, model)
