# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for duplicate-heading selector suffixing in index extract/build, FTS query and neighbors, and context suggest filtering of suffixed headings
# relates: [clutch/context.py, clutch/index.py]
# owner: engine
# verified: 22c08c90
# hash: 714bff77a26e67b421d2202a360c8a9924a659138f3ec482074553220aa19c91
import hashlib
from types import SimpleNamespace as NS

import duckdb
import pytest

from clutch import context, index
from clutch.merge import MERGE_CREATOR
from clutch.seams import LocalFileSystem
from tests.git_fake import GitFake

DATA = b"# Top\na\n## Dup\nb\n## Dup\nc\n## Dup (2)\nd\n"


class Store:
    def call_keys(self, prefix):
        return []


def test_extract_collision_and_python_compatibility():
    selectors = [row[1] for row in index._extract("doc.md", DATA)[4]]
    assert selectors == ["doc.md#Top", "doc.md#Dup", "doc.md#Dup (2)", "doc.md#Dup (2) (2)"]
    assert [row[1] for row in index._extract("a.py", b"def name(): pass\nclass C:\n def method(self): pass\n")[4]] == ["a.py::name", "a.py::C", "a.py::C.method"]


@pytest.mark.asyncio
async def test_refresh_and_fts(tmp_path):
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE files (path VARCHAR, kind VARCHAR, purpose VARCHAR, relates VARCHAR, owner VARCHAR, hash VARCHAR, size BIGINT)")
    conn.execute("CREATE TABLE chunks (path VARCHAR, selector VARCHAR, text VARCHAR, tokens BIGINT)")
    conn.execute("INSERT INTO files VALUES ('doc.md', '', '', '[]', '', ?, ?)", [hashlib.sha256(DATA).hexdigest(), len(DATA)])
    conn.execute("INSERT INTO chunks VALUES ('doc.md', 'doc.md#Dup', 'Dup alpha', 2), ('doc.md', 'doc.md#Dup', 'Dup beta', 2)")
    for table in ("files", "chunks"):
        conn.execute(f"COPY {table} TO ? (FORMAT PARQUET)", [str(tmp_path / f"{table}.parquet")])
    conn.close()
    (tmp_path / "doc.md").write_bytes(DATA)
    config = NS(state_dir=tmp_path, index=NS(embed=None))
    options = dict(fs=LocalFileSystem(), exec_=None, env={}, creator=MERGE_CREATOR, directory=tmp_path)
    git = GitFake(ls_files=["doc.md"])
    findings = await index.build(config, tmp_path, git=git, store=Store(), **options)
    conn = index.open_parquet_views(tmp_path, fs=options["fs"])
    assert findings == []
    assert [row[0] for row in conn.execute("SELECT selector FROM chunks ORDER BY selector").fetchall()] == ["doc.md#Dup", "doc.md#Dup (2)", "doc.md#Dup (2) (2)", "doc.md#Top"]
    result = await index.query(config, tmp_path, "Dup", **options)
    assert result.outcome == "found"
    result = await index.neighbors(config, tmp_path, "Dup", **options)
    assert (result.outcome, result.mode) == ("no_match", "fulltext")
    conn.close()


def test_suggest_filters_only_suffixed_headings_with_base():
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE files (path VARCHAR)")
    conn.execute("CREATE TABLE chunks (path VARCHAR, selector VARCHAR, text VARCHAR)")
    conn.execute("CREATE TABLE touches (ticket VARCHAR, path VARCHAR)")
    conn.execute("INSERT INTO files VALUES ('doc.md'), ('a.py')")
    conn.executemany(
        "INSERT INTO chunks VALUES (?, ?, ?)", [("doc.md", selector, "alpha bravo") for selector in ("doc.md#Dup", "doc.md#Dup (2)", "doc.md#Solo (2)")] + [("a.py", "a.py::name", "alpha bravo")]
    )
    _, sections = context.suggest(conn, "ticket", [], [], "`alpha bravo`")
    assert sections == [("a.py::name", "matches alpha, bravo"), ("doc.md#Dup", "matches alpha, bravo"), ("doc.md#Solo (2)", "matches alpha, bravo")]
    conn.close()
