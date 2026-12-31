"""Project cache placement, publication and independent readers."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the project index cache: directory placement under XDG or an override, help text that describes the layout, atomic publishing of the Parquet and sidecar.duckdb files with embedding reuse, embedding and full-text search with fallback, and refusals when index files are missing or corrupt.
# relates: [clutch/__main__.py, clutch/box.py, clutch/index.py, clutch/merge.py, tests/unit/test_index_build.py]
# owner: engine
# verified: 22c08c90
# hash: 90efd16fba6116d8d84c2779af7a315a1ac7278ae13e0421a473927d0c4e4e26

import hashlib

import duckdb
import pytest

from clutch import index
from clutch.__main__ import _parser, _subparsers
from clutch.box import Box
from clutch.merge import MERGE_CREATOR
from tests.unit.test_index_build import Exec, rig, run  # noqa: F401


def test_project_paths(tmp_path):
    root = tmp_path / "checkout" / ".."
    digest = hashlib.sha256(str(tmp_path.resolve()).encode()).hexdigest()[:16]
    env = {"XDG_DATA_HOME": str(tmp_path / "xdg")}
    # Distinguish an unresolved checkout hash, ignored XDG and ignored overrides.
    assert index.index_dir(root, env={}, home=tmp_path, project_id=" ") == tmp_path / ".local/share/clutch/indexes" / digest
    assert index.index_dir(root, env=env) == tmp_path / "xdg/clutch/indexes" / digest
    assert index.index_dir(root, env=env, data_dir=tmp_path, project_id="named") == tmp_path / "indexes/named"


@pytest.mark.parametrize("group,verb", [("index", "build"), ("index", "query"), ("context", "suggest")])
def test_layout_help(group, verb):
    help_text = _subparsers(_subparsers(_parser()).choices[group]).choices[verb].format_help()
    assert all(word in help_text for word in ("~/.local/share/clutch/indexes/<project_id>/", "Parquet", "sidecar.duckdb"))
    assert "<state_dir>/index.duckdb" not in help_text


@pytest.mark.asyncio
async def test_publish_and_reuse(rig, monkeypatch):
    swaps = []
    replace = rig.fs.replace

    def record(src, dst):
        swaps.append((src, dst))
        replace(src, dst)

    monkeypatch.setattr(rig.fs, "replace", record)
    rig.config.index.embed = ["fake"]
    env = {"XDG_DATA_HOME": str(rig.root / "data")}
    target = rig.root / "data/clutch/indexes/demo"
    options = dict(fs=rig.fs, git=rig.git, exec_=rig.exec, env=env, store=rig.store, creator=rig.creator, project_id="demo")
    await index.build(rig.config, rig.root, **options)
    names = ["files.parquet", "chunks.parquet", "touches.parquet", "calls.parquet", "sidecar.duckdb"]
    # Direct writes bypass replace, and leaked temp files survive in the directory.
    assert swaps == [(target / f".{name}.tmp", target / name) for name in names]
    assert sorted(p.name for p in target.iterdir()) == sorted(names)
    with duckdb.connect(str(target / "sidecar.duckdb"), read_only=True) as conn:
        assert conn.execute("SHOW TABLES").fetchall() == [("embeddings",), ("fts_chunks",)]
        assert [row[0] for row in conn.execute("DESCRIBE embeddings").fetchall()] == ["selector", "vec"]
    rig.exec.calls.clear()
    with index.open_parquet_views(target, fs=rig.fs) as reader, duckdb.connect(":memory:") as other:
        await index.build(rig.config, rig.root, **options)
        # An unconditional re-embed would invoke the executor on unchanged chunks.
        assert not rig.exec.calls
        (target / "sidecar.duckdb").unlink()
        assert reader.execute("SELECT selector FROM chunks WHERE path = 'a.md' ORDER BY selector").fetchall() == [("a.md#First",), ("a.md#Next",)]
        assert other.execute("SELECT path FROM read_parquet(?) ORDER BY path", [str(target / "files.parquet")]).fetchall() == [("a.md",), ("b.py",)]


@pytest.mark.asyncio
async def test_search_and_fallback(rig):
    rig.creator = MERGE_CREATOR  # Load installed extensions without attempting installation.
    rig.config.index.embed = ["fake"]
    box = Box(rig.root / "box", rig.fs)
    ref, _ = box.enqueue(message_class="suggestion", origin="test", summary="world cache")
    box.enqueue(message_class="suggestion", origin="test", summary="unrelated")

    class Vectors(Exec):
        async def run(self, argv, **kwargs):
            text = kwargs["stdin_path"].read_text()
            return 0, "[1,0]" if "world" in text else "[0,1]", ""

    rig.exec = Vectors()
    await run(rig)
    # Reopening the prior HNSW sidecar must leave both search modes usable.
    await run(rig)
    # A mismatched selector join or a VSS-only build loses these matches.
    for search, selector in [(index.query, "a.md#First"), (index.neighbors, f"box:{ref}#summary")]:
        for mode, reply in [("embedding", (0, "[1,0]", "")), ("fulltext", (1, "", ""))]:
            result = await search(rig.config, rig.root, "world", directory=rig.root, fs=rig.fs, exec_=Exec([reply]), env={}, creator=rig.creator, limit=1)
            assert (result.mode, [hit.selector for hit in result.hits]) == (mode, [selector])


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["files.parquet", "chunks.parquet", "sidecar.duckdb"])
async def test_refusals(rig, name):
    await run(rig)
    path = rig.root / name
    path.unlink()
    # Distinguish omitted size checks from treating corruption as a missing file.
    for outcome in ("no_index", "index_unreadable"):
        for search in (index.query, index.neighbors):
            result = await search(rig.config, rig.root, "world", directory=rig.root, fs=rig.fs, exec_=rig.exec, env={}, creator=rig.creator)
            assert result.outcome == outcome
        path.write_bytes(b"corrupt")
