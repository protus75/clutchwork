# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the rendered Implement prompt spec's Task steps tell the agent to drop unrequested code on retry and to run the affected unit tests, leaving integration suites to Check, before replying ok.
# relates: [clutch/specs/__init__.py]
# owner: clutch/specs/__init__.py
# verified: bff1b886
# hash: 0bae4bf8ece09c5acfdd267c9e275da52f641fa2637f12ef0927ac3ab5c95a34
from pathlib import Path

import pytest

from clutch.specs import load_spec, render


@pytest.mark.parametrize(
    ("step", "required"),
    [
        # A retry could preserve the unrequested behavior behind a different implementation.
        (2, "If a retry lesson tells you to remove unrequested code, remove it instead of rewriting the same behavior another way."),
        # Verification alone can miss regressions in tests outside the fence.
        (3, "Before replying `ok`, run the unit tests that import or drive each changed production module, or the whole unit suite if that is quicker."),
        # Expanding the unit run to integration suites or coverage gates duplicates Check.
        (3, "leave the full integration suites, coverage gates and base comparisons to Check"),
    ],
)
def test_implement_retry_and_unit_checks(step, required):
    text = (Path(__file__).resolve().parents[2] / "clutch/specs/implement.md").read_text()
    spec = load_spec(text)
    rendered = render(spec, {name: "fixture" for name in spec.inputs})
    task = rendered.split("## Task\n", 1)[1].split("## Inputs\n", 1)[0]
    instruction = task.split(f"\n{step}. ", 1)[1].split(f"\n{step + 1}. ", 1)[0]
    assert required in " ".join(instruction.split())
