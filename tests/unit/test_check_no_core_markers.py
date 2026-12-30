"""Hosts can pass Check without any agent conduct files."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Pins that clutch.hostfiles is gone, the core_drift gate is unregistered from gates and Check, and Check gates pass a workspace with no agent conduct markers
# relates: [clutch/gates.py, clutch/stages.py]
# owner: engine
# verified: 4309497d
# hash: 793d39309d2fdf848b8586fff0d1cd4b517046d598d62464502299bf8d570282

from importlib import import_module

import pytest

from clutch import gates, stages


def test_hostfiles_module_removed():
    # Even an empty compatibility module would still import.
    with pytest.raises(ModuleNotFoundError, match=r"^No module named 'clutch\.hostfiles'$"):
        import_module("clutch.hostfiles")


def test_core_drift_removed_from_gates_and_check_gates():
    # Removing only the registration or only the gate leaves the other behind.
    assert "core_drift" not in gates.ENGINE_GATE_CODES
    assert all(gate.code != "core_drift" for gate in stages.CHECK_GATES)


def test_check_gates_pass_without_conduct_markers(tmp_path):
    artifact = stages.Evidence(
        stem="update-widget",
        head_sha="abc123",
        claimed="ok",
        scope_fence=["widget.py"],
        changed_files=["widget.py"],
        inserted_lines=1,
        verification=[stages.CommandResult(argv=["check"], rc=0, tail="passed")],
        run_record="".join(f"## {section}\nok\n" for section in stages.RUN_RECORD_SECTIONS),
    )
    # A marker requirement under any gate name would reject this clean workspace.
    result = gates.run_gates(stages.CHECK_GATES, artifact, tmp_path)
    assert result.passed, result.hard_failures
