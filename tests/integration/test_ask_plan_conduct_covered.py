# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks the plan-ticket-drain and plan-ticket-serve prompts check host conduct rules before running any clutch verb and tell covered rules apart from conflicts
# relates: [clutch/ask.py, clutch/config.py, tests/integration/test_config.py]
# owner: engine
# verified: 26524726
# hash: 6af527b33cf3c25b37928608c610854754bd635bb269061a9a8b437b303e2526
import pytest

from clutch import ask
from clutch.config import load_config
from tests.config_helpers import VALID

pytestmark = pytest.mark.disk_io_skip


@pytest.mark.parametrize("kind", ["plan-ticket-drain", "plan-ticket-serve"])
def test_conduct_check_precedes_verbs_and_distinguishes_conflicts(kind, tmp_path):
    (tmp_path / "config.yaml").write_text(VALID)
    text = ask.render(kind, "", load_config(None, cwd=tmp_path), tmp_path)

    assert text.index("run no clutch verb") < text.index("clutch view status")
    assert "explicit override for queue actions" in text.split("Before you start:", 1)[1].split("\n- ", 2)[1]
    assert "continue without waiting" in text
