---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge
- mcp-index-query

## Context
- docs/antigravity-plan.md#Open decisions
- clutch/index.py
- clutch/statedb.py::default_data_dir
- clutch/context.py
- clutch/author.py::context_block
- clutch/stages.py::related_files
- clutch/merge.py::refresh_index
- clutch/training.py::index_files
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/__main__.py::_run_context_suggest
- clutch/__main__.py::_run_index_query
- clutch/__main__.py::_run_index
- docs/how-clutch-works.md#14. Project index
- tests/integration/test_index_extensions.py::test_index_source_uses_seams

## Goal / Why
Today the project index stores all five tables (`files`, `chunks`, `embeddings`, `touches`, `calls`) inside a single per-repo `<state_dir>/index.duckdb` file. That couples bulk table reads (`context suggest`, Author/Implement hints, `training export`, and external DuckDB/Polars readers) to the DuckDB database file and leaves index artifacts inside target repo `.clutch/` state directories.

When this ticket is done (roadmap row 228, `docs/antigravity-plan.md` decision 26), `clutch index build` stores each project's bulk index tables as lock-free Parquet files (`files.parquet`, `chunks.parquet`, `touches.parquet`, `calls.parquet`) under `~/.local/share/clutch/indexes/<project_id>/` (respecting `XDG_DATA_HOME` via `clutch.statedb.default_data_dir`), atomically swapped on rebuild via temp file + `fs.replace`, while keeping only the disposable VSS (`HNSW`) and FTS search indexes keyed by `selector` in `sidecar.duckdb` (also atomically swapped). `index.query` and `index.neighbors` open `sidecar.duckdb` read-only and join top-K search hits against `read_parquet(...)` on `selector`, while Parquet-only consumers (`context.suggest_for_stem`, `context.hint_block`, `author.context_block`, `training.index_files`) read the Parquet files directly with zero lock contention and no sidecar dependency.

## Boundary contract
### Project index storage and query API
- disposition: replace
- owner: clutch/index.py
- consumers: clutch/__main__.py, clutch/mcp.py, clutch/context.py, clutch/author.py, clutch/stages.py, clutch/merge.py, clutch/training.py
- observable change: replaces `<state_dir>/index.duckdb` with per-project `<data_dir>/indexes/<project_id>/{files,chunks,touches,calls}.parquet` plus disposable `<data_dir>/indexes/<project_id>/sidecar.duckdb` holding only selector-keyed VSS (`embeddings(selector, vec)`) and FTS (`fts_chunks(selector, text)` + `fts_main_fts_chunks`) search indexes. Adds `PARQUET_TABLES`, `SIDECAR_NAME`, `project_id_for`, `index_dir`, `parquet_path`, `sidecar_path`, and `open_parquet_views`. `build`, `query`, and `neighbors` accept optional `index_dir` / `project_id` overrides and default to `index_dir(root, env=env, project_id=project_id)`. `query` and `neighbors` join sidecar hits against `read_parquet(...)` on `selector`.
- compatibility: breaking storage-location and schema replacement with no dual-path fallback to `<state_dir>/index.duckdb`; every in-repo consumer and test is updated in the same change. External `QueryResult`/`QueryHit`/`Neighbors`/`Hit` return types, CLI exit codes, and MCP `structuredContent` fields are preserved.
- acceptance: `index build` writes all four Parquet files and `sidecar.duckdb` under `<data_dir>/indexes/<project_id>/` via atomic replace, leaves no bulk tables (`files`, `chunks`, `touches`, `calls`) inside `sidecar.duckdb`, and `query`/`neighbors` return ranked hits joining sidecar results against `read_parquet(...)` while Parquet files are readable concurrently without opening `sidecar.duckdb`.
- tests: new `tests/unit/test_index_parquet_sidecar.py` plus updated existing index, context, author, merge, training, and MCP tests
- post-merge source of truth: clutch/index.py

### Parquet-only index readers and CLI/MCP callers
- disposition: extend
- owner: clutch/context.py, clutch/author.py, clutch/stages.py, clutch/merge.py, clutch/training.py, clutch/mcp.py, clutch/__main__.py
- consumers: CLI (`index build`, `index query`, `context suggest`, `training export`), MCP (`clutch_index_query`, `clutch_context_suggest`), Author/Implement prompt builders, post-merge refresh
- observable change: `context.suggest_for_stem`, `context.hint_block`, `author.context_block`, and `training.index_files` take `index_dir: Path` and read `{files,chunks,touches}.parquet` through in-memory DuckDB `read_parquet(...)` views with no `index.duckdb` file read. `stages.related_files` accepts optional `index_dir` and passes `index.index_dir(ctx.repo, env=ctx.env)` from `implement_stage`. `merge.refresh_index` checks `files.parquet` under `index.index_dir(ctx.repo, env=ctx.env)`. CLI help and `docs/how-clutch-works.md` §14 document the new storage layout.
- compatibility: in-place replacement of the `<state_dir>/index.duckdb` path across all call sites; preserves all user-visible CLI output lines, refusal codes, and exit codes.
- acceptance: `context suggest`, `author.context_block`, `stages.related_files`, `merge.refresh_index`, `training.index_files`, and `clutch_context_suggest`/`clutch_index_query` all operate against the Parquet + sidecar directory with zero lock contention.
- tests: `tests/unit/test_index_parquet_sidecar.py` and the updated consumer unit/integration tests listed in Verification
- post-merge source of truth: clutch/context.py, clutch/author.py, clutch/stages.py, clutch/merge.py, clutch/training.py, clutch/mcp.py, clutch/__main__.py

## Scope in / Scope out
Scope in:
- In `clutch/index.py`:
  - Define `PARQUET_TABLES = ("files", "chunks", "touches", "calls")` and `SIDECAR_NAME = "sidecar.duckdb"`.
  - Add `project_id_for(root, *, project_id=None) -> str` (returning explicit `project_id` when non-blank, else `hashlib.sha256(str(Path(root).resolve()).encode("utf-8")).hexdigest()[:16]`), `index_dir(root, *, env=None, home=None, project_id=None, data_dir=None) -> Path` using `clutch.statedb.default_data_dir(env, home) / "indexes" / project_id_for(root, project_id=project_id)`, `parquet_path(directory, table) -> Path`, `sidecar_path(directory) -> Path`, and `open_parquet_views(directory, *, fs, connect=duckdb.connect, tables=("files", "chunks", "touches"))` (verifying each table's `.parquet` exists via `fs.size`, opening `connect(":memory:")`, and creating views over `read_parquet(...)`).
  - Keep `clutch/index.py` compliant with `test_index_source_uses_seams`: never import `os`, `subprocess`, `time`, or `datetime`, never call `open(...)` or raw `duckdb.connect(...)`, and do all filesystem operations through the injected `fs` seam (`fs.mkdir`, `fs.size`, `fs.read_bytes`, `fs.write`, `fs.replace`, `fs.remove`).
  - Update `build(...)` to accept optional `index_dir=None, project_id=None`, create the target directory via `fs.mkdir`, open a temporary sidecar database (`target / f".{SIDECAR_NAME}.tmp"`, removing any stale temp first via `fs.remove`), load extensions via `creator.load` before running SQL statements, load existing Parquet tables (and existing `embeddings` from `sidecar.duckdb` when `vss` is enabled) for incremental reuse, run the existing incremental updates with `embeddings (selector VARCHAR, vec FLOAT[N])`, export each table in `PARQUET_TABLES` to `target / f".{table}.parquet.tmp"` via `COPY ... TO ... (FORMAT PARQUET)` and atomically swap via `fs.replace`, strip bulk tables (`files`, `chunks`, `touches`, `calls`) from the sidecar so `sidecar.duckdb` holds only `fts_chunks (selector VARCHAR, text VARCHAR)` (with `PRAGMA create_fts_index('fts_chunks', 'selector', 'text', overwrite=1)` whenever `fts` is loaded so fulltext fallback always works) and `embeddings (selector VARCHAR, vec FLOAT[N])` (with HNSW index when `vss` and `git_available` and `embeddings` exists), close the temp sidecar, and atomically swap it into `sidecar.duckdb` via `fs.replace`. Update `_Creator.create` so FTS targets `fts_chunks`.
  - Update `query(...)` and `neighbors(...)` to accept optional `index_dir=None, project_id=None`, check `files.parquet`, `chunks.parquet`, and `sidecar.duckdb` via `fs.size`, open `sidecar.duckdb` with `connect(str(sidecar), read_only=True)`, run VSS (`embeddings`) or FTS (`fts_main_fts_chunks.match_bm25(...)`) keyed by `selector`, and join hits against `read_parquet(...)` for `chunks.parquet` and `files.parquet`.
- Update consumers in place (no dual-path `<state_dir>/index.duckdb` fallback):
  - `clutch/context.py`: `hint_block` and `suggest_for_stem` take `index_dir: Path` and read `{files,chunks,touches}.parquet` via `index.open_parquet_views` (no sidecar required).
  - `clutch/author.py`: `context_block` takes `index_dir: Path` and reads via `index.open_parquet_views`; its caller in `author.py` passes `index.index_dir(checkout.repo, env=checkout.env)`.
  - `clutch/stages.py`: `related_files(config, ticket, *, hint=hint_block, index_dir=None)` passes `index_dir` to `hint`, and the call site in `implement_stage` passes `index_dir=index.index_dir(ctx.repo, env=ctx.env)`.
  - `clutch/merge.py`: `refresh_index` checks `ctx.fs.size(index.parquet_path(index.index_dir(ctx.repo, env=ctx.env), "files"))` instead of `state_dir / "index.duckdb"`.
  - `clutch/training.py`: `index_files(index_dir, size, connect=duckdb.connect)` checks `files.parquet` and `touches.parquet` with `size` and queries them via `connect(":memory:")` and `read_parquet(?)`.
  - `clutch/mcp.py`: `clutch_context_suggest` passes `index.index_dir(checkout.repo, env=self.env)` to `context.suggest_for_stem`.
  - `clutch/__main__.py`: update `_run_context_suggest`, `handle_context`, and `handle_training` to pass `index.index_dir(repo, env=env)`; update CLI help text for `context suggest`, `index build`, and `index query` to reference `~/.local/share/clutch/indexes/<project_id>/` instead of `<state_dir>/index.duckdb`.
- Update `docs/how-clutch-works.md` section `## 14. Project index` to describe the Parquet bulk tables under `~/.local/share/clutch/indexes/<project_id>/` and the disposable VSS/FTS `sidecar.duckdb`.
- Add `tests/unit/test_index_parquet_sidecar.py` covering path resolution (`XDG_DATA_HOME` and explicit `project_id`), atomic Parquet + sidecar swaps via `fs.replace`, sidecar table minimality (no `files`/`chunks`/`touches`/`calls` tables in `sidecar.duckdb`), concurrent lock-free Parquet reads via `read_parquet(...)`, `query`/`neighbors` joining sidecar hits to Parquet, and missing/corrupt Parquet or sidecar refusal outcomes.
- Update the existing index and consumer tests fenced below for the Parquet + sidecar layout and selector-keyed `embeddings` schema, keeping their behavioral assertions intact.

Scope out:
- `clutch/fold.py` (`query_project_index` and its fold tests `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`), `clutch/docfacets.py`, and `clutch/backup.py` are out of scope to stay disjoint from parallel tickets.
- Adding Polars as a dependency (Parquet files are standard format readable by DuckDB, Polars, or any Parquet reader without adding a package).
- Historical regression script `tests/regress_index_fts_duplicate_selector.py` and plan/roadmap documents apart from `docs/how-clutch-works.md`.

## Scope fence
- clutch/index.py
- clutch/context.py
- clutch/author.py
- clutch/stages.py
- clutch/merge.py
- clutch/training.py
- clutch/mcp.py
- clutch/__main__.py
- docs/how-clutch-works.md
- tests/unit/test_index_parquet_sidecar.py
- tests/unit/test_index_build.py
- tests/unit/test_index_sources.py
- tests/unit/test_index_query.py
- tests/unit/test_index_neighbors.py
- tests/unit/test_index_fts_duplicate_selector.py
- tests/unit/test_context_suggest_verb.py
- tests/unit/test_author_context_block.py
- tests/unit/test_implement_related_files.py
- tests/unit/test_merge_index_hook.py
- tests/unit/test_training_index_join.py
- tests/unit/test_mcp_index_query.py
- tests/unit/test_mcp_tools.py
- tests/integration/test_index_cli.py
- tests/integration/test_context_suggest_cli.py
- tests/integration/test_index_extensions.py
- tests/integration/test_index_neighbors_fulltext.py

## Acceptance criteria
1. `index.index_dir(root, env={"XDG_DATA_HOME": ...})` resolves to `<XDG_DATA_HOME>/clutch/indexes/<project_id>` (and `~/.local/share/clutch/indexes/<project_id>` when `XDG_DATA_HOME` is unset), honoring an explicit `project_id` and never placing files under `<state_dir>/index.duckdb`; checked by `./dev.py test tests/unit/test_index_parquet_sidecar.py`.
2. `index.build` writes `files.parquet`, `chunks.parquet`, `touches.parquet`, `calls.parquet`, and `sidecar.duckdb` via temp files atomically swapped with `fs.replace` (leaving no `.tmp` files behind), and `sidecar.duckdb` contains no `files`, `chunks`, `touches`, or `calls` tables (only `fts_chunks` and, when `index.embed` succeeds, `embeddings(selector, vec)`); checked by `./dev.py test tests/unit/test_index_parquet_sidecar.py`.
3. `index.query` and `index.neighbors` open `sidecar.duckdb` with `read_only=True`, join top-K sidecar hits against `read_parquet(...)` on `selector`, return ranked results for both FTS and embedding modes (and fall back from failed embedding to FTS), and return `no_index` (not an unhandled exception) when any required Parquet file or `sidecar.duckdb` is absent; checked by `./dev.py test tests/unit/test_index_parquet_sidecar.py tests/unit/test_index_query.py tests/unit/test_index_neighbors.py`.
4. Parquet-only consumers (`context.suggest_for_stem`, `context.hint_block`, `author.context_block`, `training.index_files`) read the Parquet files directly through in-memory DuckDB `read_parquet(...)` views and succeed even when `sidecar.duckdb` is absent or removed, returning `no_index` / `unavailable: no_index` / `{}` only when required Parquet files are missing; checked by `./dev.py test tests/unit/test_index_parquet_sidecar.py tests/unit/test_context_suggest_verb.py tests/unit/test_author_context_block.py tests/unit/test_implement_related_files.py tests/unit/test_training_index_join.py`.
5. `clutch/index.py` uses only injected seams (no raw `os`, `subprocess`, `time`, `datetime`, `open`, or `duckdb.connect` calls), and all updated unit and integration index/consumer/MCP tests pass; checked by `./dev.py test tests/unit/test_index_parquet_sidecar.py tests/unit/test_index_build.py tests/unit/test_index_sources.py tests/unit/test_index_query.py tests/unit/test_index_neighbors.py tests/unit/test_index_fts_duplicate_selector.py tests/unit/test_context_suggest_verb.py tests/unit/test_author_context_block.py tests/unit/test_implement_related_files.py tests/unit/test_merge_index_hook.py tests/unit/test_training_index_join.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_tools.py tests/integration/test_index_cli.py tests/integration/test_context_suggest_cli.py tests/integration/test_index_extensions.py tests/integration/test_index_neighbors_fulltext.py`.
6. CLI help for `index build`, `index query`, and `context suggest` and `docs/how-clutch-works.md` section `## 14. Project index` describe the `~/.local/share/clutch/indexes/<project_id>/` Parquet + sidecar layout and no longer name `<state_dir>/index.duckdb`; CLI help is checked in memory by `./dev.py test tests/unit/test_index_parquet_sidecar.py tests/unit/test_main_help.py` and the doc section by `./dev.py test tests/integration/test_context_suggest_cli.py`.

## Verification
```
./dev.py test tests/unit/test_index_parquet_sidecar.py tests/unit/test_index_build.py tests/unit/test_index_sources.py tests/unit/test_index_query.py tests/unit/test_index_neighbors.py tests/unit/test_index_fts_duplicate_selector.py tests/unit/test_context_suggest_verb.py tests/unit/test_author_context_block.py tests/unit/test_implement_related_files.py tests/unit/test_merge_index_hook.py tests/unit/test_training_index_join.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_tools.py tests/unit/test_main_help.py tests/integration/test_index_cli.py tests/integration/test_context_suggest_cli.py tests/integration/test_index_extensions.py tests/integration/test_index_neighbors_fulltext.py
```

## Definition of rejected
The branch is rejected if `<state_dir>/index.duckdb` is still written or kept as a dual-path fallback in any fenced module, if `sidecar.duckdb` retains bulk `files`/`chunks`/`touches`/`calls` tables, if Parquet or sidecar writes are not atomically swapped through `fs.replace`, if `clutch/index.py` bypasses injected seams, or if any consumer still requires `sidecar.duckdb` to read bulk Parquet tables.

## Time budget
- expected: 25m
- stuck: 50m
