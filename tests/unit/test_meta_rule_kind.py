# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the `rule` meta kind: vocabulary parity with config, refresh stamping, kind_mismatch detection in check, fill refusing mismatched files without writing or asking, and the check_meta stage reporting mismatches as meta_drift without refreshing or committing.
# relates: [clutch/config.py, clutch/meta.py, clutch/metafill.py, clutch/stages.py, tests/git_fake.py]
# owner: engine
# verified: d79e7852
# hash: 58e6e54759a63ff142584566383bf7b65e854ba291c94307a3b27fbf966af983
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import get_args
from unittest.mock import AsyncMock

import pytest

from clutch import meta, metafill, stages
from clutch.config import MetaKind, MetaPath
from tests.git_fake import GitFake

ROOT = Path("/repo")


class MemoryFS:
    def __init__(self, files):
        self.files = {ROOT / path: text.encode() for path, text in files.items()}

    def read_bytes(self, path):
        return self.files[path]

    def write(self, path, data):
        self.files[path] = data

    def entries(self, path):
        return [p.name for p in self.files if p.parent == path]


def config(kind):
    return SimpleNamespace(meta=SimpleNamespace(paths=[MetaPath(root="rules/", kind=kind)]))


def block(kind, purpose="purpose", stale=False):
    body = "content\n"
    fields = dict(schema="clutch.meta/1.0", kind=kind, purpose=purpose, relates=[], owner="engine", verified="old", hash="stale" if stale else meta.digest(body))
    return meta.compose(fields, body, 0, ".md")[0]


def test_vocabulary_and_refresh():
    assert "rule" in meta.KINDS
    assert meta.KINDS == set(get_args(MetaKind))
    assert MetaPath(root="rules/", kind="rule").kind == "rule"
    path = "rules/new.md"
    fs = MemoryFS({path: "content\n"})
    assert meta.refresh(config("rule"), ROOT, fs, [path], "123456789") == ([path], [])
    fields, body, _ = meta.parse(fs.read_bytes(ROOT / path).decode(), ".md")
    assert fields["kind"] == "rule"
    assert body == "content\n"
    assert meta.refresh(config("rule"), ROOT, fs, [path], "123456789") == ([], [])


@pytest.mark.parametrize("expected,actual,mismatch", [("rule", "spec", True), ("spec", "rule", True), ("rule", "rule", False), ("spec", "spec", False), ("doc", "plan", False), ("rule", "doc", False)])
def test_check_pairs(expected, actual, mismatch):
    path = "rules/a.md"
    fs = MemoryFS({path: block(actual)})
    assert ((path, "kind_mismatch") in meta.check(config(expected), ROOT, fs, [path], "abc")) is mismatch


@pytest.mark.parametrize("purpose,stale", [("purpose", False), ("purpose", True), ("", False), ("", True)])
def test_fill_rejects_without_writing_or_asking(purpose, stale):
    path = "rules/a.md"
    original = block("spec", purpose, stale)
    fs = MemoryFS({path: original})
    ask = AsyncMock()
    assert asyncio.run(metafill.fill(config("rule"), ROOT, fs, [path], "123456789", None, ask)) == ([], [(path, "kind_mismatch")])
    ask.assert_not_awaited()
    assert fs.read_bytes(ROOT / path) == original.encode()
    assert meta.refresh(config("rule"), ROOT, fs, [path], "123456789") == ([], [path])
    assert fs.read_bytes(ROOT / path) == original.encode()


def test_check_stage_reports_mismatch_without_refresh():
    path = "rules/a.md"
    original = block("spec", stale=True)
    fs = MemoryFS({path: original})
    git = GitFake(diff_names=[path], ls_files=[path], rev_parse="123456789")
    ctx = SimpleNamespace(repo=ROOT, worktree=lambda stem: ROOT, fs=fs, git=git, config=config("rule"))
    # A mismatch must stay intact and take precedence over its stale hash.
    # Avoid a model invocation while exercising the stage's refresh path.
    import unittest.mock as mock

    with mock.patch.object(metafill, "fill", AsyncMock(return_value=([], [(path, "kind_mismatch")]))), mock.patch.object(metafill, "make_ask"), mock.patch("clutch.specs.load_spec", return_value=None):
        ctx.specs_dir = ROOT
        ctx.driver = SimpleNamespace(journal=SimpleNamespace(read=lambda: []))
        with mock.patch.object(Path, "read_text", return_value="spec"):
            findings = asyncio.run(stages.check_meta(ctx, SimpleNamespace(stem="work")))
    assert [(f.code, f.message) for f in findings] == [("meta_drift", f"{path}: kind_mismatch")]
    assert "meta.paths" in findings[0].paved_road
    assert fs.read_bytes(ROOT / path) == original.encode()
    assert not [call for call in git.calls if call[0] == "commit"]
