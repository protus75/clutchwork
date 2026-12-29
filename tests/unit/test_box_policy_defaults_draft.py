# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that box policy defaults keep every Suggestion Box row as a draft except roadmap rows, that config overrides apply to only the named row, and that GO alone never confirms a report.
# relates: [clutch/config.py, clutch/policy.py]
# owner: engine
# verified: a6bd6060
# hash: ddb3991928f14ea24b4069b91aa2a0c19cb93df1b125cdcfd08380460f7c9c99
from clutch.config import BOX_POLICY_DEFAULTS, load_config
from clutch.policy import start_state


def test_box_policy_defaults_and_override(tmp_path):
    # Catch any shipped opt-in outside the roadmap, or a drafted roadmap.
    assert BOX_POLICY_DEFAULTS == {row: "confirmed" if row == "roadmap_row" else "draft" for row in BOX_POLICY_DEFAULTS}

    path = tmp_path / "config.yaml"
    text = """schema_version: 1
state_dir: state
providers:
  - name: claude
    kind: cli
    package: test-cli
    models_by_tier: {low: low, medium: medium, high: high, max: max}
    limits: {concurrency: 1}
routing:
  - {tier: medium, surface: review, candidates: [{provider: claude}]}
review: {}
merge: {}
engine_plane_safety_inventory: [engine/]
"""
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
