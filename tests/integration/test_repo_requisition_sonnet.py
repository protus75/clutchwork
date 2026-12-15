# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Repository provider routing by tier and surface
# relates: [clutch/config.py, clutch/providers.py]
# owner: engine
# verified: bebc26dd
# hash: d2fb7dcceaa2bee0e1fc8f2f3034bbb22a8d0d19061f3cd9998df263a9f78884
from pathlib import Path

import pytest

from clutch.config import load_config
from clutch.providers import resolve


@pytest.mark.parametrize(
    ("tier", "surface", "provider", "model"),
    [
        ("low", "requisition_review", "claude", "claude-sonnet-5-5"),
        ("medium", "requisition_review", "claude", "claude-sonnet-5-5"),
        ("high", "requisition_review", "claude", "claude-opus-5-5"),
        ("max", "requisition_review", "claude", "claude-opus-5-5"),
        ("low", "review", "claude", "claude-opus-5-5"),
        ("medium", "review", "claude", "claude-opus-5-5"),
        ("high", "review", "claude", "claude-opus-5-5"),
        ("max", "review", "claude", "claude-opus-5-5"),
        ("low", "implement", "codex", "gpt-6.1-sol"),
        ("medium", "implement", "codex", "gpt-6.1-sol"),
        ("high", "implement", "codex", "gpt-6.1-sol"),
        ("max", "implement", "codex", "gpt-6.1-sol"),
    ],
)
def test_repository_routes(tier, surface, provider, model):
    root = Path(__file__).resolve().parents[2]
    served = resolve(load_config(root / "config.yaml", cwd=root), tier, surface)
    assert (served.provider.name, served.model) == (provider, model)
