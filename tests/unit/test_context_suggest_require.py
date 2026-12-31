# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: require selectors for context suggestions
# relates: [clutch/__main__.py, clutch/context.py]
# owner: engine
# verified: 22c08c90
# hash: 7b720cc6784ee768616a85930e4c23acb600b66f0a9f62d938efb86c1f69bca9
from pathlib import Path
from types import SimpleNamespace

from clutch import context
from clutch.__main__ import _run_context_suggest


class FS:
    def read_bytes(self, path):
        return b"## Goal / Why\ntext\n## Scope fence\n- file\n"

    def size(self, path):
        return 1


class Connection:
    def execute(self, sql):
        pass

    def close(self):
        pass


def test_require_empty_and_suggested(monkeypatch, capsys):
    config = SimpleNamespace(state_dir=Path("/state"))
    monkeypatch.setattr(context, "suggest", lambda *args: ([], []))

    def run():
        return _run_context_suggest(config, Path("/repo"), "demo", fs=FS(), connect=lambda *args, **kwargs: Connection(), require=True)

    assert run() == 1
    assert capsys.readouterr().out == "context suggest: none\n"
    monkeypatch.setattr(context, "suggest", lambda *args: ([("other", "related")], []))
    assert run() == 0
    assert capsys.readouterr().out == "context suggest: suggested\n- other  # related\n"
