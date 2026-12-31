"""Incremental, rebuildable project index."""

import ast
import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import duckdb

from clutch import meta, statedb
from clutch.box import BOX_DIR, Box, BoxError, parse_record
from clutch.evidence.store import SKIP
from clutch.git import GitError
from clutch.seams import ExecutableNotFound

EMBED_TIMEOUT_S = 60
KINDS = ("box", "roadmap", "decision")
_FLOAT_MAX = 3.4028234663852886e38
PARQUET_TABLES = ("files", "chunks", "touches", "calls")
SIDECAR_NAME = "sidecar.duckdb"


def project_id_for(root, *, project_id=None) -> str:
    if project_id and project_id.strip():
        return project_id
    return hashlib.sha256(str(Path(root).resolve()).encode("utf-8")).hexdigest()[:16]


def index_dir(root, *, env=None, home=None, project_id=None, data_dir=None) -> Path:
    base = Path(data_dir) if data_dir is not None else statedb.default_data_dir(env, home)
    return base / "indexes" / project_id_for(root, project_id=project_id)


def parquet_path(directory, table) -> Path:
    if table not in PARQUET_TABLES:
        raise ValueError(f"unknown index table: {table}")
    return Path(directory) / f"{table}.parquet"


def sidecar_path(directory) -> Path:
    return Path(directory) / SIDECAR_NAME


def _literal(path):
    return "'" + str(path).replace("'", "''") + "'"


def open_parquet_views(directory, *, fs, connect=duckdb.connect, tables=("files", "chunks", "touches")):
    paths = {table: parquet_path(directory, table) for table in tables}
    for path in paths.values():
        fs.size(path)
    conn = connect(":memory:")
    try:
        for table, path in paths.items():
            conn.execute(f"CREATE VIEW {table} AS SELECT * FROM read_parquet({_literal(path)})")
        return conn
    except Exception:
        conn.close()
        raise


class IndexCreator(Protocol):
    def load(self, connection, kind: str) -> list[str]: ...

    def create(self, connection, kind: str) -> list[str]: ...


class _Creator:
    def load(self, connection, kind):
        try:
            connection.execute(f"LOAD {kind}")
        except duckdb.Error:
            try:
                connection.execute(f"INSTALL {kind}")
                connection.execute(f"LOAD {kind}")
            except duckdb.Error as exc:
                return [f"{kind} unavailable: {exc}"]
        return []

    def create(self, connection, kind):
        try:
            if kind == "vss":
                connection.execute("SET hnsw_enable_experimental_persistence = true")
                connection.execute("CREATE INDEX IF NOT EXISTS embeddings_hnsw ON embeddings USING HNSW (vec)")
            else:
                connection.execute("PRAGMA create_fts_index('fts_chunks', 'selector', 'text', overwrite=1)")
        except duckdb.Error as exc:
            return [f"{kind} unavailable: {exc}"]
        return []


default_creator = _Creator()


def _exists(conn, table):
    return bool(conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?", [table]).fetchone()[0])


def _extract(path, data):
    kind, purpose, relates, owner = "", "", [], ""
    chunks = []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return kind, purpose, relates, owner, chunks
    suffix = Path(path).suffix
    try:
        fields, _, _ = meta.parse(text, suffix)
    except meta.Malformed:
        fields = None
    tree = None
    if suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            pass
        if tree is not None:
            doc = ast.get_docstring(tree)
            if doc:
                purpose = doc.splitlines()[0]
    if fields is not None:
        kind, purpose, relates, owner = (fields[k] for k in ("kind", "purpose", "relates", "owner"))
    if suffix == ".md":
        headings = []
        offset = 0
        fenced = False
        for line in text.splitlines(keepends=True):
            if line.strip().startswith("```"):
                fenced = not fenced
            elif not fenced and (heading := re.match(r"^#{1,6}[ \t]+(.*?)[ \t]*$", line.rstrip("\r\n"))):
                title = re.sub(r"[ \t]+#+[ \t]*$", "", heading.group(1)).strip()
                headings.append((offset, title))
            offset += len(line)
        used = set()
        for i, (start, title) in enumerate(headings):
            chunk = text[start : headings[i + 1][0] if i + 1 < len(headings) else len(text)]
            candidate = f"{path}#{title}"
            n = 2
            while candidate in used:
                candidate = f"{path}#{title} ({n})"
                n += 1
            used.add(candidate)
            chunks.append((path, candidate, chunk, len(chunk.split())))
    elif tree is not None:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                segment = ast.get_source_segment(text, node)
                chunks.append((path, f"{path}::{node.name}", segment, len(segment.split())))
                if isinstance(node, ast.ClassDef):
                    for method in node.body:
                        if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            segment = ast.get_source_segment(text, method)
                            chunks.append((path, f"{path}::{node.name}.{method.name}", segment, len(segment.split())))
    return kind, purpose, relates, owner, chunks


def _write_entry(conn, path, files_row, chunks, has_embeddings):
    if has_embeddings:
        conn.execute("DELETE FROM embeddings WHERE selector IN (SELECT selector FROM chunks WHERE path = ?)", [path])
    for table in ("files", "chunks"):
        conn.execute(f"DELETE FROM {table} WHERE path = ?", [path])
    if files_row is not None:
        conn.execute("INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?)", files_row)
        for chunk in chunks:
            conn.execute("INSERT INTO chunks VALUES (?, ?, ?, ?)", chunk)


async def embed_text(config, root, text, *, fs, exec_, env, length=None) -> tuple[list[float] | None, str | None]:
    if not config.index.embed:
        return None, "embed_unconfigured"
    return await _embed_vector(config, root, fs, exec_, env, text, length)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    norm_a, norm_b = math.hypot(*a), math.hypot(*b)
    if not norm_a or not norm_b or not math.isfinite(norm_a) or not math.isfinite(norm_b):
        return 0.0
    if a == b:
        return 1.0
    score = math.fsum((x / norm_a) * (y / norm_b) for x, y in zip(a, b, strict=True))
    return max(-1.0, min(1.0, score))


def bm25_scores(query: str, documents: Sequence[str], *, k1: float = 1.5, b: float = 0.75) -> list[float]:
    def tokens(text):
        return re.findall(r"[a-z0-9]+", text.lower())

    terms = tokens(query)
    docs = [tokens(text) for text in documents]
    n = len(docs)
    if not n or not terms or not (avgdl := sum(map(len, docs)) / n):
        return [0.0] * n
    df = Counter(t for doc in docs for t in set(doc))
    idf = {t: math.log((n - df[t] + 0.5) / (df[t] + 0.5) + 1.0) for t in dict.fromkeys(terms)}

    def raw(doc):
        counts = Counter(doc)
        penalty = k1 * (1.0 - b + b * len(doc) / avgdl)
        return sum(weight * (tf * (k1 + 1.0)) / (tf + penalty) for t, weight in idf.items() if (tf := counts[t]) > 0)

    self_score = raw(terms)
    return [min(1.0, raw(doc) / self_score) for doc in docs]


async def _embed_vector(config, root, fs, exec_, env, text, length):
    temp = config.state_dir / "index-embed-input.tmp"
    fs.write(temp, text.encode())
    try:
        try:
            rc, stdout, _ = await exec_.run(config.index.embed, cwd=root, env=env, timeout=EMBED_TIMEOUT_S, stdin_path=temp)
            reason = f"exit {rc}" if rc else None
        except (ExecutableNotFound, TimeoutError, OSError) as exc:
            reason = f"exec {type(exc).__name__}"
    finally:
        fs.remove(temp)
    if reason is None:
        try:
            vector = json.loads(stdout)
        except ValueError, TypeError:
            reason = "not json"
        else:
            if not isinstance(vector, list) or not vector or any(type(x) not in (int, float) or abs(x) > _FLOAT_MAX or not math.isfinite(x) for x in vector):
                reason = "not a vector"
            elif length is not None and len(vector) != length:
                reason = f"length {len(vector)} != {length}"
    return (vector if reason is None else None), reason


async def _embed(conn, config, root, fs, exec_, env):
    exists = _exists(conn, "embeddings")
    length = None
    if exists:
        typename = conn.execute("SELECT data_type FROM information_schema.columns WHERE table_name = 'embeddings' AND column_name = 'vec'").fetchone()[0]
        length = int(re.search(r"\[(\d+)\]$", typename).group(1))
    query = "SELECT selector, text FROM chunks"
    if exists:
        query += " WHERE NOT EXISTS (SELECT 1 FROM embeddings e WHERE e.selector = chunks.selector)"
    for selector, text in conn.execute(query).fetchall():
        vector, reason = await _embed_vector(config, root, fs, exec_, env, text, length)
        if reason:
            conn.execute("DROP TABLE IF EXISTS embeddings")
            return [f"embed_failed: {selector}: {reason}"]
        if length is None:
            length = len(vector)
            conn.execute(f"CREATE TABLE embeddings (selector VARCHAR, vec FLOAT[{length}])")
        conn.execute("INSERT INTO embeddings VALUES (?, ?)", [selector, vector])
    return []


@dataclass(frozen=True)
class Hit:
    kind: str
    ref: str
    selector: str
    text: str
    score: float


@dataclass(frozen=True)
class Neighbors:
    outcome: str
    mode: str = ""
    hits: tuple[Hit, ...] = ()
    findings: tuple[str, ...] = ()


def _search_join(source):
    return f" FROM {source} d JOIN read_parquet(?) c ON d.selector = c.selector JOIN read_parquet(?) f ON c.path = f.path"


async def neighbors(config, root, text, *, fs, exec_, env, creator, limit=5, kinds=KINDS, exclude=(), connect=duckdb.connect, directory=None, project_id=None):
    """Find indexed box messages, roadmap rows and decisions."""
    if not isinstance(text, str):
        error = "text: not a string"
    elif not text.strip():
        error = "text: blank"
    elif len(text) > 8000:
        error = "text: longer than 8000 characters"
    elif type(limit) is not int or not 1 <= limit <= 50:
        error = "limit: not an integer in 1..50"
    elif not isinstance(kinds, (list, tuple, set, frozenset)) or not kinds or any(k not in KINDS for k in kinds) or len(set(kinds)) != len(kinds):
        error = "kinds: not a non-empty collection of distinct members of box, roadmap, decision"
    elif not isinstance(exclude, (list, tuple, set, frozenset)) or len(exclude) > 50 or any(not isinstance(x, str) or not x for x in exclude):
        error = "exclude: not a collection of at most 50 non-empty strings"
    else:
        error = None
    if error:
        return Neighbors("invalid_input", findings=(f"invalid_input: {error}",))
    target = directory or index_dir(root, env=env, project_id=project_id)
    path = sidecar_path(target)
    files, chunks = parquet_path(target, "files"), parquet_path(target, "chunks")
    try:
        fs.size(files)
        fs.size(chunks)
        fs.size(path)
    except FileNotFoundError:
        return Neighbors("no_index")
    except OSError as exc:
        return Neighbors("index_unreadable", findings=(f"index_unreadable: {exc}",))
    try:
        conn = connect(str(path), read_only=True)
    except Exception as exc:
        return Neighbors("index_unreadable", findings=(f"index_unreadable: {exc}",))
    try:
        try:
            # roadmap leads to runner and merge, which can import index.
            from clutch import roadmap

            # Check both required tables even if the search has no candidates.
            conn.execute("SELECT path, kind FROM read_parquet(?) LIMIT 0", [str(files)])
            conn.execute("SELECT path, selector, text FROM read_parquet(?) LIMIT 0", [str(chunks)])
            findings = []
            mode = "fulltext"
            if config.index.embed:
                loaded = creator.load(conn, "vss")
                if loaded:
                    reason = loaded[0]
                elif not _exists(conn, "embeddings"):
                    reason = "embeddings table missing"
                else:
                    typename = conn.execute("SELECT data_type FROM information_schema.columns WHERE table_name = 'embeddings' AND column_name = 'vec'").fetchone()[0]
                    length = int(re.search(r"\[(\d+)\]$", typename).group(1))
                    vector, reason = await _embed_vector(config, root, fs, exec_, env, text.strip(), length)
                if reason:
                    findings.append(f"embed_failed: {reason}")
                else:
                    mode = "embedding"
            if mode == "fulltext":
                loaded = creator.load(conn, "fts")
                if loaded:
                    return Neighbors("fulltext_unavailable", findings=tuple(findings + list(loaded)))
                if not conn.execute("SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'fts_main_fts_chunks'").fetchone()[0]:
                    return Neighbors("fulltext_unavailable", findings=tuple(findings + ["fts unavailable: index missing"]))
                source = "fts_chunks"
                score = "fts_main_fts_chunks.match_bm25(d.selector, ?)"
                params = [text.strip()]
            else:
                source = "embeddings"
                score = f"1 - array_cosine_distance(d.vec, CAST(? AS FLOAT[{length}]))"
                params = [vector]
            # Apply kind and reference filters before limiting ranked results.
            sql = f"""
                WITH candidates AS (
                    SELECT c.path, c.selector, c.text, {score} AS score,
                        CASE
                            WHEN f.kind = 'box' AND starts_with(c.path, 'box:') AND c.selector = c.path || '#summary' THEN 'box'
                            WHEN c.path = ? AND starts_with(c.selector, c.path || '#row ') THEN 'roadmap'
                            WHEN f.kind = 'decision' THEN 'decision'
                        END AS kind
                    {_search_join(source)}
                )
                SELECT kind,
                    CASE kind WHEN 'box' THEN path[5:] WHEN 'roadmap' THEN selector[length(path)+2:] ELSE path END AS ref,
                    selector, text, score
                FROM candidates
                WHERE isfinite(score) AND list_contains(?, kind) AND NOT list_contains(?::VARCHAR[], ref)
                ORDER BY score DESC, selector LIMIT ?
            """
            params.extend([roadmap.ROADMAP, str(chunks), str(files), list(kinds), list(exclude), limit])
            hits = tuple(Hit(*row) for row in conn.execute(sql, params).fetchall())
            return Neighbors("found" if hits else "no_match", mode, hits, tuple(findings))
        except duckdb.Error as exc:
            return Neighbors("index_unreadable", findings=(f"index_unreadable: {exc}",))
    finally:
        conn.close()


@dataclass(frozen=True)
class QueryHit:
    path: str
    kind: str
    selector: str
    purpose: str
    relates: tuple[str, ...]
    owner: str
    score: float


@dataclass(frozen=True)
class QueryResult:
    outcome: str
    mode: str = ""
    hits: tuple[QueryHit, ...] = ()
    findings: tuple[str, ...] = ()


async def query(config, root, text, *, fs, exec_, env, creator, limit=10, connect=duckdb.connect, directory=None, project_id=None):
    """Search indexed repository chunks without a writer lock."""
    if not isinstance(text, str) or not text.strip() or len(text) > 8000:
        return QueryResult("invalid_input", findings=("invalid_input: text must be non-blank and at most 8000 characters",))
    if type(limit) is not int or not 1 <= limit <= 50:
        return QueryResult("invalid_input", findings=("invalid_input: limit must be an integer in 1..50",))
    target = directory or index_dir(root, env=env, project_id=project_id)
    path = sidecar_path(target)
    files, chunks = parquet_path(target, "files"), parquet_path(target, "chunks")
    try:
        fs.size(files)
        fs.size(chunks)
        fs.size(path)
    except FileNotFoundError:
        return QueryResult("no_index")
    except OSError as exc:
        return QueryResult("index_unreadable", findings=(f"index_unreadable: {exc}",))
    try:
        conn = connect(str(path), read_only=True)
    except (OSError, duckdb.Error) as exc:
        return QueryResult("index_unreadable", findings=(f"index_unreadable: {exc}",))
    try:
        try:
            conn.execute("SELECT path, kind, purpose, relates, owner FROM read_parquet(?) LIMIT 0", [str(files)])
            conn.execute("SELECT path, selector, text FROM read_parquet(?) LIMIT 0", [str(chunks)])
            findings = []
            mode = "fulltext"
            if config.index.embed:
                try:
                    loaded = creator.load(conn, "vss")
                    if loaded:
                        reason = loaded[0]
                    elif not _exists(conn, "embeddings"):
                        reason = "embeddings table missing"
                    else:
                        typename = conn.execute("SELECT data_type FROM information_schema.columns WHERE table_name = 'embeddings' AND column_name = 'vec'").fetchone()[0]
                        length = int(re.search(r"\[(\d+)\]$", typename).group(1))
                        vector, reason = await _embed_vector(config, root, fs, exec_, env, text.strip(), length)
                except Exception as exc:
                    reason = str(exc)
                if reason:
                    findings.append(f"embed_failed: {reason}")
                else:
                    mode = "embedding"
            if mode == "fulltext":
                try:
                    loaded = creator.load(conn, "fts")
                    available = not loaded and conn.execute("SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'fts_main_fts_chunks'").fetchone()[0]
                except (OSError, duckdb.Error) as exc:
                    loaded, available = [f"fts unavailable: {exc}"], False
                if not available:
                    return QueryResult("fulltext_unavailable", findings=tuple(findings + (list(loaded) or ["fts unavailable: index missing"])))
                score = "fts_main_fts_chunks.match_bm25(d.selector, ?)"
                source = "fts_chunks"
                params = [text.strip()]
            else:
                score = f"1 - array_cosine_distance(d.vec, CAST(? AS FLOAT[{length}]))"
                source = "embeddings"
                params = [vector]
            sql = f"""
                WITH candidates AS (
                    SELECT c.path, f.kind, c.selector, f.purpose, f.relates, f.owner, {score} AS score
                    {_search_join(source)}
                    WHERE NOT c.path LIKE 'box:%' AND NOT c.path LIKE 'tickets/%'
                )
                SELECT * FROM candidates WHERE isfinite(score) ORDER BY score DESC, selector LIMIT ?
            """
            hits = []
            params.extend([str(chunks), str(files), limit])
            for path, kind, selector, purpose, relates, owner, value in conn.execute(sql, params).fetchall():
                try:
                    parsed = json.loads(relates)
                    parsed = tuple(x for x in parsed if isinstance(x, str)) if isinstance(parsed, list) else ()
                except TypeError, ValueError:
                    parsed = ()
                hits.append(QueryHit(path, kind, selector, purpose, parsed, owner, float(value)))
            hits = tuple(hits)
            return QueryResult("found" if hits else "no_match", mode, hits, tuple(findings))
        except (OSError, duckdb.Error) as exc:
            return QueryResult("index_unreadable", findings=(f"index_unreadable: {exc}",))
    finally:
        conn.close()


def _reuse_embeddings(conn, fs, path):
    try:
        fs.size(path)
        conn.execute(f"ATTACH {_literal(path)} AS prev (READ_ONLY)")
        try:
            conn.execute("CREATE TABLE embeddings AS SELECT selector, vec FROM prev.embeddings")
        finally:
            conn.execute("DETACH prev")
    except OSError, duckdb.Error:
        # A missing or unreadable cache can be regenerated from chunks.
        return


async def build(config, root, *, fs, git, exec_, env, store, creator, connect=duckdb.connect, directory=None, project_id=None):
    """Build the index and return closed-outcome findings."""
    target = directory or index_dir(root, env=env, project_id=project_id)
    tmp_sidecar = target / f".{SIDECAR_NAME}.tmp"
    try:
        fs.mkdir(target)
        try:
            fs.size(tmp_sidecar)
        except FileNotFoundError:
            pass
        else:
            fs.remove(tmp_sidecar)
        conn = connect(str(tmp_sidecar))
    except Exception as exc:
        return [f"db_open_failed: {exc}"]
    try:
        extension_findings = []
        vss = False
        if config.index.embed:
            loaded = creator.load(conn, "vss")
            extension_findings.extend(loaded)
            vss = not loaded
        loaded = creator.load(conn, "fts")
        extension_findings.extend(loaded)
        fts = not loaded
        findings = []
        box_finding = []
        schemas = {
            "files": "(path VARCHAR, kind VARCHAR, purpose VARCHAR, relates VARCHAR, owner VARCHAR, hash VARCHAR, size BIGINT)",
            "chunks": "(path VARCHAR, selector VARCHAR, text VARCHAR, tokens BIGINT)",
            "touches": "(ticket VARCHAR, commit_sha VARCHAR, path VARCHAR)",
            "calls": "(key VARCHAR, stem VARCHAR, surface VARCHAR, tree_before VARCHAR, tree_after VARCHAR, changed_paths VARCHAR[])",
        }
        for table in PARQUET_TABLES:
            path = parquet_path(target, table)
            try:
                fs.size(path)
            except FileNotFoundError:
                conn.execute(f"CREATE TABLE {table} {schemas[table]}")
            else:
                conn.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet(?)", [str(path)])
        if vss:
            _reuse_embeddings(conn, fs, sidecar_path(target))
        git_available = True
        try:
            paths = await git.ls_files(root)
        except GitError as exc:
            git_available = False
            findings.append(f"git_failed: {exc}")
        else:
            paths = sorted(p for p in paths if Path(p).suffix in (".md", ".py") and (not p.startswith("tickets/") or (Path(p).parent == Path("tickets/decisions") and Path(p).suffix == ".md")))
            old = dict(conn.execute("SELECT path, hash FROM files").fetchall())
            dup_paths = {row[0] for row in conn.execute("SELECT path FROM chunks GROUP BY path, selector HAVING COUNT(*) > 1").fetchall()}
            has_embeddings = vss and _exists(conn, "embeddings")
            try:
                messages = {f"box:{message.id}": message for message in Box(config.state_dir / BOX_DIR, fs).messages()}
            except BoxError as exc:
                box_finding = [f"box_unreadable: {exc}"]
                messages = {}
            keep = set(paths) | set(messages)
            if box_finding:
                keep |= {path for path in old if path.startswith("box:")}
            for path in sorted(set(old) - keep):
                _write_entry(conn, path, None, [], has_embeddings)
            for path in paths:
                data = fs.read_bytes(root / path)
                digest = hashlib.sha256(data).hexdigest()
                if old.get(path) == digest and path not in dup_paths:
                    continue
                if Path(path).parent == Path("tickets/decisions"):
                    kind, purpose, relates, owner, chunks = "decision", "", [], "", []
                    try:
                        record, body = parse_record(data.decode("utf-8"))
                    except UnicodeDecodeError, BoxError:
                        pass
                    else:
                        purpose = next((line.strip() for line in body.splitlines() if line.strip()), "")
                        if body.strip():
                            chunks.append((path, f"{path}#{record.id}", body, len(body.split())))
                else:
                    kind, purpose, relates, owner, chunks = _extract(path, data)
                    if path == "docs/roadmap.md":
                        # roadmap leads to runner and merge, which can import index.
                        from clutch import roadmap

                        if path != roadmap.ROADMAP:
                            continue
                        try:
                            rows = roadmap.parse(data.decode("utf-8"))
                        except roadmap.Refusal, ValueError, UnicodeDecodeError:
                            pass
                        else:
                            for row in rows:
                                text = f"{row.stem}: {row.content}"
                                chunks.append((path, f"{path}#row {row.number}", text, len(text.split())))
                _write_entry(conn, path, [path, kind, purpose, json.dumps(relates), owner, digest, len(data)], chunks, has_embeddings)
            for path, message in messages.items():
                data = message.summary.encode("utf-8")
                digest = hashlib.sha256(data).hexdigest()
                if old.get(path) == digest:
                    continue
                chunks = [(path, f"{path}#summary", message.summary, len(message.summary.split()))]
                _write_entry(conn, path, [path, "box", message.summary.splitlines()[0].strip(), "[]", message.origin, digest, len(data)], chunks, has_embeddings)
            if vss:
                findings.extend(await _embed(conn, config, root, fs, exec_, env))
        try:
            touches = await git.ticket_touches(root)
        except GitError as exc:
            findings.append(f"git_failed: {exc}")
        else:
            existing = set(conn.execute("SELECT DISTINCT ticket, commit_sha FROM touches").fetchall())
            for ticket, sha, paths in touches:
                if (ticket, sha) not in existing:
                    for path in paths:
                        conn.execute("INSERT INTO touches VALUES (?, ?, ?)", [ticket, sha, path])
                    existing.add((ticket, sha))
        existing_calls = {row[0] for row in conn.execute("SELECT key FROM calls").fetchall()}
        for key in store.call_keys(""):
            if key in existing_calls:
                continue
            try:
                start = store.read_record(key, "start")
                if start is SKIP:
                    continue
                try:
                    end = store.read_record(key, "end")
                except FileNotFoundError:
                    continue
                if end is SKIP:
                    continue
            except Exception:
                findings.append(f"call_unreadable: {key}")
                continue
            conn.execute(
                "INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?)",
                [key, start.stem or "", start.surface, start.repo.tree_before if start.repo else "", end.repo.tree_after if end.repo else "", end.repo.changed_paths if end.repo else []],
            )
        findings.extend(box_finding)
        findings.extend(extension_findings)
        for table in PARQUET_TABLES:
            tmp = target / f".{table}.parquet.tmp"
            conn.execute(f"COPY {table} TO {_literal(tmp)} (FORMAT PARQUET)")
            fs.replace(tmp, parquet_path(target, table))
        conn.execute("CREATE TABLE fts_chunks AS SELECT selector, text FROM chunks")
        for table in PARQUET_TABLES:
            conn.execute(f"DROP TABLE {table}")
        if fts:
            findings.extend(creator.create(conn, "fts"))
        if vss and git_available and _exists(conn, "embeddings"):
            findings.extend(creator.create(conn, "vss"))
    finally:
        conn.close()
    fs.replace(tmp_sidecar, sidecar_path(target))
    return findings
