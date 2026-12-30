# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test main host group
# relates: [clutch/__init__.py, clutch/__main__.py, clutch/hostfiles.py]
# owner: engine
# verified: 4309497d
# hash: 25db8a0361da3e45fea697d6e3bd5bd3ea2431830f7d398852fa1620f5e35774
import argparse
from pathlib import Path

import pytest

import clutch
from clutch import __main__ as entry


def test_host_group_parses():
    parser = entry._parser()
    for name in ("docs", "doctor"):
        args = parser.parse_args(["host", name])
        assert (args.verb, args.host_verb) == ("host", name)
    for argv in (["host"], ["host", "core"], ["host", "docs", "extra"], ["host", "doctor", "--once"]):
        with pytest.raises(SystemExit) as exc:
            parser.parse_args(argv)
        assert exc.value.code == 2


def test_old_names_refuse():
    parser = entry._parser()
    top = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    group = next(a for a in top.choices["host"]._actions if isinstance(a, argparse._SubParsersAction))
    for name in ("docs", "doctor"):
        assert name not in top.choices and name in group.choices
        with pytest.raises(SystemExit) as exc:
            parser.parse_args([name])
        assert exc.value.code == 2


def test_docs_and_doctor_need_no_config(tmp_path, capsys):
    assert entry.main(["host", "docs"], cwd=tmp_path, env={}) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert [line.split("  ")[0] for line in out.splitlines()] == [
        str(Path(clutch.__file__).parent / "docs" / f"host-{name}.md") for name in ("authoring", "running", "contract", "qwen", "antigravity", "training")
    ]
    assert entry.main(["host", "doctor"], cwd=tmp_path, env={}) == 2
    out, err = capsys.readouterr()
    assert err == ""
    lines = out.splitlines()
    assert lines[0] == "doctor: failed"
    assert [line.split()[1].rstrip(":") for line in lines[1:]] == ["venv", "config", "git", "lock", "journal"]
    assert lines[2].endswith("; repair the selected config and rerun host doctor")
    assert lines[3] == "FAIL git: not checked: config did not load; fix the config and rerun host doctor"
    assert list(tmp_path.iterdir()) == []
