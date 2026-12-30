# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that box policy defaults keep every Suggestion Box row as a draft except roadmap rows, that config overrides apply to only the named row, and that GO alone never confirms a report.
# relates: [clutch/config.py, clutch/policy.py]
# owner: engine
# verified: d7b6b045
# hash: a52db3212713132a9c672f6b204d044161f7c1435fea3fd338e561fb188f1ee2
from clutch.config import BOX_POLICY_DEFAULTS, load_config
from clutch.policy import start_state
from tests.config_fixture import build_config


def test_box_policy_defaults_and_override(tmp_path):
    # Catch any shipped opt-in outside the roadmap, or a drafted roadmap.
    assert BOX_POLICY_DEFAULTS == {row: "confirmed" if row == "roadmap_row" else "draft" for row in BOX_POLICY_DEFAULTS}

    path = tmp_path / "config.yaml"
    text = build_config(
        state_dir="state",
        routing=[{"tier": "medium", "surface": "review", "candidates": [{"provider": "claude"}]}],
        inventory=("engine/",),
    )
    path.write_text(text)
    cfg = load_config(None, cwd=tmp_path)
    # Catch loader defaults diverging from the shipped table.
    assert cfg.box_policy == BOX_POLICY_DEFAULTS
    path.write_text(text + "box_policy: {failure_report: confirmed}\n")
    override = load_config(None, cwd=tmp_path)
    # Catch dropped overrides and overrides leaking to other rows.
    assert override.box_policy == {**BOX_POLICY_DEFAULTS, "failure_report": "confirmed"}

    for row in BOX_POLICY_DEFAULTS:
        if row == "roadmap_row":
            continue
        # GO alone must never confirm a report, and a configured opt-in must work.
        assert start_state(cfg, row=row, fence=("src/",), gate_bypass=(), go=True) == "draft"
        cfg.box_policy[row] = "confirmed"
        assert start_state(cfg, row=row, fence=("src/",), gate_bypass=(), go=True, reopen=False) == "confirmed"
