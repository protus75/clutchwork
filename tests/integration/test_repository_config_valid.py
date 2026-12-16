# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the repository's config.yaml loads and every routing row resolves its candidates and passes the panel and judge checks. Also checks that edited copies with schema or reference errors are rejected, that placeholder models are reported as problems, and that valid model changes are accepted without pinning specific values.
# relates: [clutch/config.py, clutch/providers.py]
# owner: engine
# verified: 811dd5f5
# hash: e0a691c72fe906d1da08b9ad14c3016cacedb39d6e809b63ef77fab1d811335e
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml

from clutch.config import ConfigError, load_config, load_config_text
from clutch.providers import PLACEHOLDER, ProviderSetupError, candidates, judge_independence_finding, panel_slots_finding

ROOT = Path(__file__).resolve().parents[2]


def config_problems(config) -> list[str]:
    problems = []
    for route in config.routing:
        # Isolate each row so an earlier matching row cannot hide its candidates.
        row_config = SimpleNamespace(routing=[route], providers=config.providers)
        try:
            candidates(row_config, route.tier, route.surface, route.kinds[0] if route.kinds else None)
        except ProviderSetupError as error:
            problems.append(str(error))
    for check in (panel_slots_finding, judge_independence_finding):
        if (problem := check(config)) is not None:
            problems.append(problem)
    return problems


@pytest.fixture(scope="module")
def real_config():
    return load_config(None, cwd=ROOT)


@pytest.fixture
def repository_mapping(real_config):
    return yaml.safe_load((ROOT / "config.yaml").read_text())


def test_repository_config_valid(real_config):
    # Reject resolving only a preferred route or comparing against pinned values.
    assert config_problems(real_config) == []


@pytest.mark.parametrize("defect", ["unknown_key", "non_positive_concurrency", "empty_routing", "unknown_provider"])
def test_invalid_repository_copy(repository_mapping, tmp_path, defect):
    if defect == "unknown_key":
        repository_mapping[f"unknown-key-{uuid4()}"] = True
    elif defect == "non_positive_concurrency":
        repository_mapping["providers"][0]["limits"]["concurrency"] = 0
    elif defect == "empty_routing":
        repository_mapping["routing"] = []
    else:
        repository_mapping["routing"][0]["candidates"][0]["provider"] = f"no-such-provider-{uuid4()}"
    path = tmp_path / "config.yaml"
    # Reject loaders that silently accept the selected schema/reference defect.
    with pytest.raises(ConfigError):
        load_config_text(yaml.safe_dump(repository_mapping), path=path, cwd=tmp_path)


def test_placeholder_model_is_a_problem(repository_mapping, tmp_path):
    repository_mapping["routing"][-1]["candidates"][-1]["model"] = PLACEHOLDER
    path = tmp_path / "config.yaml"
    # Reject checking just the first route or ignoring unresolved placeholders.
    assert config_problems(load_config_text(yaml.safe_dump(repository_mapping), path=path, cwd=tmp_path))


def test_valid_model_change_is_accepted(repository_mapping, real_config, tmp_path):
    config = real_config
    served = [candidates(config, row.tier, row.surface, row.kinds[0] if row.kinds else None)[0] for row in config.routing]
    target, replacement = next((index, other.model) for index, current in enumerate(served) for other in served if other.model != current.model)
    repository_mapping["routing"][target]["candidates"][0]["model"] = replacement
    path = tmp_path / "config.yaml"
    # Reject pinning the original model despite the altered config being valid.
    assert config_problems(load_config_text(yaml.safe_dump(repository_mapping), path=path, cwd=tmp_path)) == []


def test_value_pinning_test_is_removed():
    # Reject leaving the old test alongside its replacement.
    assert not Path(__file__).with_name("test_config_implement_sol.py").exists()
