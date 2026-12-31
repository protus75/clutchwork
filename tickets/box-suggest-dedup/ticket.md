---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- index-parquet-vss-sidecar

## Context
- docs/provider-roles-plan.md#4. Dedup at filing
- clutch/index.py::_embed_vector
- clutch/box.py::Message
- clutch/box.py::Box
- clutch/box.py::suggest
- clutch/statedb.py::StateDB.add_suggestion_box_item
- clutch/statedb.py::StateDB.list_suggestion_box
- clutch/statedb.py::StateDB.resolve_suggestion_box_item
- clutch/statedb.py::StateDB.list_impromptu_rows
- clutch/statedb.py::StateDB.list_roadmap_rows
- clutch/triage.py::_settle_pass
- tests/unit/test_suggest_box.py::test_suggest_output
- docs/how-clutch-works.md#9.1 Messages
- docs/how-clutch-works.md#9.2 Triage

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md

## Goal / Why
Deliver release `0.9.0` roadmap row 248 (`box-suggest-dedup`, `docs/provider-roles-plan.md` §4): add embedding and full-text (BM25) near-duplicate detection when filing suggestions and machine side-findings into the Suggestion Box (`clutch/box.py` and `state.duckdb` `suggestion_box`), matching against pending `suggestion_box` items, `impromptu_rows`, and `roadmap_rows`; show near-duplicate candidates above threshold instead of silently merging; allow confirming a duplicate to increment the earlier message's duplicate count and link the new source; pass that count and linked sources to Triage as data; and provide a one-time backlog sweep for both file-backed boxes and `StateDB`.

Today `clutch box suggest` only collapses exact normalized-signature matches, so rephrased suggestions or machine side-findings that duplicate an existing `suggestion_box` item, `impromptu_rows` task, or `roadmap_rows` entry accumulate as separate pending messages, and Triage has no count of how many independent runs raised the same idea.

## Boundary contract

### Embedding and similarity helpers (`clutch/index.py`)
- disposition: extend
- owner: `clutch/index.py`
- consumers: `clutch/box.py`, unit tests
- observable change: Expose `async def embed_text(config, root, text, *, fs, exec_, env, length=None) -> tuple[list[float] | None, str | None]` (returning `(None, "embed_unconfigured")` without invoking `exec_` when `not config.index.embed`, otherwise delegating to `_embed_vector`), plus pure-Python `cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float` (returning `0.0` for empty, mismatched, or zero/non-finite norm vectors, else `dot / (norm_a * norm_b)` clamped to `[-1.0, 1.0]`) and `bm25_scores(query: str, documents: Sequence[str], *, k1: float = 1.5, b: float = 0.75) -> list[float]`. In `bm25_scores`, tokenize text with `re.findall(r"[a-z0-9]+", text.lower())`; return `[0.0] * len(documents)` when `documents` is empty, `query_tokens` is empty, or `avgdl == 0.0` (where `n = len(documents)` and `avgdl = sum(len(d) for d in doc_tokens) / n`). For each distinct token `t` in `query_tokens`, compute `df(t)` over `documents` and `idf(t) = math.log((n - df(t) + 0.5) / (df(t) + 0.5) + 1.0)`. Define `raw(toks) = sum(idf(t) * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * len(toks) / avgdl)) for t in unique_query_tokens if (tf := counts[t]) > 0)`. Compute `self_score = raw(query_tokens)` using that exact same `idf` table and `avgdl`, and return `[min(1.0, raw(d) / self_score) for d in doc_tokens]` (so any document with the exact same token multiset as `query` has `raw(d) == self_score > 0` and scores exactly `1.0` even for `n == 1`, disjoint documents score `0.0`, and partial-overlap documents without extra query-term repetition score strictly in `(0.0, 1.0)`).
- compatibility: Existing `_embed_vector`, `build`, `neighbors`, and `query` behavior and signatures are unchanged.
- acceptance: `embed_text` returns `(None, "embed_unconfigured")` when unconfigured and delegates to `_embed_vector` when configured; `cosine_similarity` returns `1.0` for identical vectors and `0.0` for orthogonal/zero/mismatched vectors; `bm25_scores` returns `1.0` for exact token matches (including on a 1-document corpus), `0.0` for disjoint documents, and strictly ordered `(0.0, 1.0)` scores for partial matches.
- tests: Unit tests in `tests/unit/test_box_suggest_dedup.py`.
- post-merge source of truth: `clutch/index.py`

### Suggestion Box dedup, duplicate counting, and backlog sweep (`clutch/box.py`)
- disposition: extend
- owner: `clutch/box.py`
- consumers: `clutch/__main__.py`, `clutch/triage.py`, future machine side-finding filers, unit tests
- observable change: Add `DEFAULT_EMBED_THRESHOLD = 0.85`, `DEFAULT_FTS_THRESHOLD = 0.5`, `DedupKind = Literal["suggestion_box", "impromptu", "roadmap"]`, and frozen dataclasses `DedupCandidate(kind, ref, text, state="pending")`, `DedupHit(kind, ref, text, score, state="pending")`, `DedupResult(outcome: Literal["found", "no_match", "unconfigured"], mode: Literal["", "embedding", "fulltext"] = "", hits: tuple[DedupHit, ...] = (), findings: tuple[str, ...] = ())`, `SuggestOutcome(action: Literal["filed", "existing", "deduplicated", "candidates"], id: str | None = None, created: bool = False, duplicate_count: int = 0, duplicate_sources: tuple[str, ...] = (), mode: Literal["", "embedding", "fulltext"] = "", hits: tuple[DedupHit, ...] = (), findings: tuple[str, ...] = ())`, `SweepGroup(canonical_id: str, duplicate_ids: tuple[str, ...], scores: tuple[float, ...])`, and `SweepResult(mode: Literal["", "embedding", "fulltext"], groups: tuple[SweepGroup, ...], applied: int = 0, findings: tuple[str, ...] = ())`. Extend `Message` with `duplicate_count: Annotated[int, Field(ge=0)] = 0` and `duplicate_sources: list[NonBlank] = Field(default_factory=list)`. Add `Box.record_duplicate(self, id: str, *, source: str) -> Message` (refusing blank `source` with `BoxError`, unknown `id` with `UnknownBoxId`, and non-pending `status` with `BoxError`; incrementing `duplicate_count` by 1, appending `source.strip()` to `duplicate_sources`, and writing atomically). Add: (1) `async def find_duplicates(summary: str, candidates: Sequence[DedupCandidate], *, config=None, root: Path | None = None, fs: FileSystem | None = None, exec_=None, env=None, threshold: float | None = None, limit: int = 5, fts_fallback: bool = True, exclude: Sequence[str] = ()) -> DedupResult` (validating `0.0 <= threshold <= 1.0` and `type(limit) is int and 1 <= limit <= 50`; filtering `exclude` and blank candidates; scoring via `index.embed_text` + `cosine_similarity` when `config.index.embed` is set, recording embed failures in `findings` and falling back to BM25 if `fts_fallback=True` else returning `DedupResult("no_match", "", (), tuple(findings))`; when `config.index.embed` is unset, returning `DedupResult("unconfigured")` if `fts_fallback=False` else scoring via `bm25_scores` with `mode="fulltext"`; sorting by `(-score, kind, ref)` and slicing `[:limit]`); (2) `async def find_statedb_duplicates(db, summary: str, *, project_id: str | None = None, config=None, root: Path | None = None, fs: FileSystem | None = None, exec_=None, env=None, threshold: float | None = None, limit: int = 5, include_merged: bool = False, exclude: Sequence[str] = ()) -> DedupResult` (loading `db.dedup_candidates(project_id=project_id, include_merged=include_merged)` and calling `find_duplicates(..., fts_fallback=True)`); (3) `async def suggest_with_dedup(state_dir, fs, journal, summary: str, *, origin: str = "session", occurrence_id: str | None = None, config=None, root: Path | None = None, exec_=None, env=None, threshold: float | None = None, limit: int = 5, duplicate_of: str | None = None, force: bool = False) -> SuggestOutcome` (refusing blank summary with `Refusal(..., code="blank_summary")` and conflicting `duplicate_of` + `force=True` with `Refusal(..., code="conflicting_options")`; recording confirmed duplicate via `Box.record_duplicate` on `duplicate_of` and returning `SuggestOutcome(action="deduplicated", id=updated.id, duplicate_count=updated.duplicate_count, duplicate_sources=tuple(updated.duplicate_sources))`; when `not force and config is not None and config.index.embed`, running `find_duplicates(..., fts_fallback=False)` against `box.pending()` and returning `SuggestOutcome(action="candidates", mode=result.mode, hits=result.hits, findings=result.findings)` if `result.outcome == "found"` without writing any new message; otherwise—including when `config.index.embed` is unset, no hit meets threshold, `force=True`, or embedding fails—calling `suggest(...)` and returning `SuggestOutcome(action="filed" if created else "existing", id=id_, created=created, findings=result_findings)`); (4) `async def sweep_duplicates(box: Box, *, config=None, root: Path | None = None, fs: FileSystem | None = None, exec_=None, env=None, threshold: float | None = None, apply: bool = False, fts_fallback: bool = True) -> SweepResult` and `async def sweep_statedb_duplicates(db, *, project_id: str | None = None, config=None, root: Path | None = None, fs: FileSystem | None = None, exec_=None, env=None, threshold: float | None = None, apply: bool = False, fts_fallback: bool = True) -> SweepResult` (grouping pending items in ascending order under the earliest highest-scoring canonical item at or above threshold, embedding each message at most once; `apply=False` mutates nothing and returns `applied=0`; `apply=True` increments the canonical item's duplicate count with `source=f"sweep:{dup_id}"`—via `Box.record_duplicate` for file boxes or `db.record_suggestion_box_duplicate` for `StateDB`—and declines each duplicate with `reason_code="already-covered"` and `link=f"duplicate-{canonical_id}"` via `Box.record_verdict` + `Box.resolve` for file boxes or existing `db.resolve_suggestion_box_item(box_id=dup_id, state="declined", link=f"duplicate-{canonical_id}", rationale=f"Grouped as duplicate of {canonical_id}", reason_code="already-covered")` for `StateDB`).
- compatibility: Historical `box/*.json` files without `duplicate_count` or `duplicate_sources` parse cleanly with defaults `0` and `[]`. Existing `suggest(...)` signature and `(id, created)` return value are unchanged.
- acceptance: Near-duplicates above threshold are surfaced without silently merging; confirming a duplicate increments `duplicate_count` and appends `duplicate_sources`; unconfigured or failing `index.embed` degrades cleanly to filing via `suggest(...)` (carrying any `embed_failed:` finding); `find_statedb_duplicates` matches across `suggestion_box`, `impromptu_rows`, and `roadmap_rows`; and both dry-run and `apply=True` sweeps group and resolve backlog duplicates accurately.
- tests: Unit tests in `tests/unit/test_box_suggest_dedup.py`.
- post-merge source of truth: `clutch/box.py`

### StateDB dedup queries and duplicate recording (`clutch/statedb.py`)
- disposition: extend
- owner: `clutch/statedb.py`
- consumers: `clutch/box.py`, unit tests
- observable change: Keep `SCHEMA_VERSION = 1` and all existing tables/columns unchanged. Existing `StateDB.resolve_suggestion_box_item` is reused by `sweep_statedb_duplicates` to decline grouped duplicates with `reason_code="already-covered"`. Add two keyword-only methods on `StateDB`: (1) `record_suggestion_box_duplicate(self, *, box_id: str, source: str, request_id: str | None = None) -> dict` inside `self._mutation("box.dedup", request_id)` (refusing blank `source` with `ValueError`, unknown `box_id` with `UnknownBoxItemError`, and non-pending `state` with `ValueError`; incrementing `payload["duplicate_count"]` by 1 and appending `source.strip()` to `payload["duplicate_sources"]` while preserving other payload keys, updating `suggestion_box.payload_json` and `updated_at`, and returning the updated row shape); (2) `dedup_candidates(self, *, project_id: str | None = None, include_merged: bool = False) -> list[dict]` returning candidate dicts (`kind`, `ref`, `project_id`, `text`, `state`) across `suggestion_box` (`state == "pending"` unless `include_merged`), `impromptu_rows`, and `roadmap_rows` (`state not in ("merged", "already_satisfied")` unless `include_merged`), optionally filtered by `project_id`, sorted deterministically by `(kind, ref)` (for `impromptu_rows` and `roadmap_rows`, `ref` is `f"{project_slug}:{stem}"` and `text` is `f"{stem}: {content}"`; for `suggestion_box`, `ref` is `box_id` and `text` is `summary`).
- compatibility: Existing `state.duckdb` schema version 1 databases and all existing `StateDB` methods remain unchanged.
- acceptance: `record_suggestion_box_duplicate` increments `duplicate_count`, links `duplicate_sources`, respects `request_id` idempotency, and fails closed on unknown/non-pending items or blank source; `dedup_candidates` returns all three tables with exact filtering and ordering.
- tests: Unit tests in `tests/unit/test_box_suggest_dedup.py` and existing `tests/unit/test_statedb.py`, `tests/unit/test_box_decline_reason_codes.py`.
- post-merge source of truth: `clutch/statedb.py`

### Triage message payload (`clutch/triage.py`)
- disposition: extend
- owner: `clutch/triage.py`
- consumers: Triage prompt rendering, unit/integration triage tests
- observable change: In `_settle_pass`, include `"duplicate_count": getattr(message, "duplicate_count", 0)` and `"duplicate_sources": list(getattr(message, "duplicate_sources", ()))` in the JSON object passed as `inputs["message"]` so Triage receives duplicate counts and sources as data.
- compatibility: Using `getattr` with defaults `0` and `()` keeps existing `SimpleNamespace`-based triage unit tests (`test_triage_neighbors_block.py`, `test_triage_panel_use.py`, `test_triage_tombstone_rejected.py`) passing unchanged.
- acceptance: Rendered triage prompt `message` JSON carries `duplicate_count` and `duplicate_sources` from the box `Message` (not omitting them or dropping non-zero counts).
- tests: Unit test `triage_duplicate_count` in `tests/unit/test_box_suggest_dedup.py` and existing triage unit tests.
- post-merge source of truth: `clutch/triage.py`

### `clutch box suggest` CLI flags (`clutch/__main__.py`)
- disposition: extend
- owner: `clutch/__main__.py`
- consumers: CLI operators, chat sessions, unit tests
- observable change: Keep positional `summary` required on `box suggest` and add optional `--duplicate-of <box_id>`, `--force`, and `--threshold <float>` flags. Update `_command(box_sub, "suggest", ...)` help and examples. In `handle_suggest`, validate `--threshold` (`0.0 <= t <= 1.0`, else `Refusal`) and invoke `suggest_with_dedup(...)` returning `SuggestOutcome` using `child_env(env, config, serving=None)`: when `outcome.action == "filed"` or `"existing"`, print `suggest: filed <id>` or `suggest: already in the box as <id>` and exit 0 (including when configured embedding fails and degrades to filing); when `outcome.action == "deduplicated"`, print `suggest: counted as duplicate of <id> (count <N>)` and exit 0; when `outcome.action == "candidates"`, print `suggest: near-duplicates found (<mode>)`, one `- <ref> (score <0.xxx>): <first_line>` line per hit, and `re-run with --duplicate-of <box_id> to count as a duplicate, or --force to file anyway` without filing a new message, and exit 0.
- compatibility: When `config.index.embed` is unset and no new flag is passed, `clutch box suggest "<summary>"` behaves identically to before without invoking any subprocess. `parser.parse_args(["box", "suggest"])` still exits 2.
- acceptance: `clutch box suggest` parses and enforces `--duplicate-of`, `--force`, and `--threshold`, shows candidates when `index.embed` matches above threshold, degrades to filing when configured embedding fails, records confirmed duplicates via `--duplicate-of`, files directly via `--force` or when `index.embed` is unset, and refuses conflicting or invalid flags with exit 2.
- tests: Unit tests in `tests/unit/test_box_suggest_dedup.py` and existing `tests/unit/test_suggest_box.py`, `tests/unit/test_main_box_group.py`, `tests/unit/test_main_help.py`.
- post-merge source of truth: `clutch/__main__.py`

## Scope in / Scope out
### Scope in
- `clutch/index.py`:
  - Add `embed_text`, `cosine_similarity`, and `bm25_scores` as specified in the boundary contract.
- `clutch/box.py`:
  - Add `DEFAULT_EMBED_THRESHOLD`, `DEFAULT_FTS_THRESHOLD`, `DedupKind`, `DedupCandidate`, `DedupHit`, `DedupResult`, `SuggestOutcome`, `SweepGroup`, `SweepResult`.
  - Add `duplicate_count` and `duplicate_sources` to `Message` and `Box.record_duplicate`.
  - Add `find_duplicates`, `find_statedb_duplicates`, `suggest_with_dedup`, `sweep_duplicates`, and `sweep_statedb_duplicates`.
- `clutch/statedb.py`:
  - Add `record_suggestion_box_duplicate` and `dedup_candidates` on `StateDB`, keeping `SCHEMA_VERSION = 1`.
- `clutch/triage.py`:
  - Pass `duplicate_count` and `duplicate_sources` in `inputs["message"]` inside `_settle_pass` via `getattr` with defaults `0` and `()`.
- `clutch/__main__.py`:
  - Add `--duplicate-of`, `--force`, and `--threshold` to `box suggest`, update its `_command` help and examples, and wire `handle_suggest` through `suggest_with_dedup`.
- Documentation updates (disjoint edits to `box suggest` and Suggestion Box sections only):
  - `clutch/docs/host-running.md`: update the `box suggest` row in the verb table to mention near-duplicate detection (`--duplicate-of`, `--force`, `--threshold`).
  - `docs/how-clutch-works.md`: update the `box suggest` row in section `2.1 Verbs`, document near-duplicate detection, `duplicate_count`/`duplicate_sources`, `StateDB` dedup against `impromptu_rows`, `roadmap_rows`, and `suggestion_box`, and backlog sweep in section `9.1 Messages`, and note in section `9.2 Triage` that `duplicate_count` and `duplicate_sources` reach Triage as message data.
  - `README.md`: update the `uv run clutch box suggest` comment line to reflect near-duplicate checking when `index.embed` is configured.
- `tests/unit/test_suggest_box.py`:
  - Update `test_suggest_output`'s fakes so `child_env` accepts `**kw` (e.g., `lambda *a, **kw: {}` or `serving=None`) and its fake `config` provides `index=SimpleNamespace(embed=None)`. Do NOT add a `getattr` fallback in engine code (`clutch/__main__.py` or `clutch/box.py`), respecting the No dual-path code rule.
  - Note: attempt 0 already passed all 67 verification tests, `ruff check`, and `ruff format`, failing only `tests/unit/test_suggest_box.py::test_suggest_output`; on retry, keep the existing implementation intact and update only `tests/unit/test_suggest_box.py`.
- `tests/unit/test_box_suggest_dedup.py`:
  - New fake-driven unit test module (using `tmp_path` and in-memory fakes only; no real repo disk reads, processes, or network) covering `embed_text`, `cosine_similarity`, `bm25_scores` (including 1-document exact match `== 1.0`), `Message` backward compatibility and `Box.record_duplicate`, `find_duplicates` (embedding, FTS fallback, embed failure fallback, unconfigured mode, threshold/limit validation, exclude), `find_statedb_duplicates` (matching across `suggestion_box`, `impromptu_rows`, `roadmap_rows`, project filtering, `include_merged`), `StateDB.record_suggestion_box_duplicate` (increment, sources, idempotency, refusal on unknown/non-pending/blank source), `suggest_with_dedup` and `clutch box suggest` CLI (unconfigured pass-through, candidate display without filing, configured-but-failing embed degrading cleanly to filing with `embed_failed:` finding, `--duplicate-of`, `--force`, conflicting/invalid flags), `sweep_duplicates` and `sweep_statedb_duplicates` (dry-run vs `apply=True`), and `triage_duplicate_count` verifying `triage._settle_pass` forwards non-zero `duplicate_count` and `duplicate_sources` in `inputs["message"]` JSON.

### Scope out
- `clutch/help.py` and the VS Code extension README: excluded because `box suggest` has no `clutch/help.py` entry and is not named in the extension README (verified on `main`), so neither `Extension help has one source` nor `Docs follow commands` forces edits there.
- Modifying `clutch/mcp.py`, `clutch/service.py`, `clutch/config.py`, or any prompt spec under `clutch/specs/` (no spec version bumps).
- Adding a new top-level or `box` subcommand (backlog sweep is exposed as pure-Python APIs `sweep_duplicates` and `sweep_statedb_duplicates`).
- Silently auto-merging suggestions above threshold without confirmation (`--duplicate-of` or explicit `apply=True` sweep).
- Migrating or rewriting existing `box/*.json` files or changing `StateDB` `SCHEMA_VERSION = 1`.
- Adding tests, fixtures, or helpers to any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/index.py
- clutch/box.py
- clutch/statedb.py
- clutch/triage.py
- clutch/__main__.py
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- README.md
- tests/unit/test_suggest_box.py
- tests/unit/test_box_suggest_dedup.py

## Acceptance criteria
1. `clutch.index.embed_text` returns `(None, "embed_unconfigured")` without calling `exec_` when `config.index.embed` is unset and delegates to `_embed_vector` when set; `cosine_similarity` returns `1.0` for identical vectors and `0.0` for orthogonal, zero-norm, or mismatched-length vectors (not raising `ZeroDivisionError` or returning `NaN`); `bm25_scores` uses the shared `idf` and `avgdl` self-normalizer so an identical-token document scores `1.0` (including on a 1-document corpus, not `< 1.0` or `0.0`), disjoint documents score `0.0`, and partial-overlap documents score strictly in `(0.0, 1.0)`, checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k index_helpers`.
2. `Message` parses historical JSON without `duplicate_count`/`duplicate_sources` defaulting to `0` and `[]`, and `Box.record_duplicate` increments `duplicate_count` and appends `duplicate_sources` on pending messages while refusing blank sources, unknown IDs, and resolved messages (not mutating resolved messages or silently ignoring unknown IDs), checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k box_record_duplicate`.
3. `find_duplicates` uses `index.embed` cosine similarity when configured, falls back to BM25 FTS when configured embedding fails and `fts_fallback=True` (recording the `embed_failed:` finding rather than crashing), returns `outcome="unconfigured"` when unconfigured and `fts_fallback=False`, enforces threshold/limit bounds (`ValueError` outside valid ranges), and orders hits by `(-score, kind, ref)` excluding refs in `exclude`, checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k find_duplicates`.
4. `StateDB` keeps `SCHEMA_VERSION == 1`, `dedup_candidates` returns deterministic `(kind, ref)`-sorted candidates across `suggestion_box`, `impromptu_rows`, and `roadmap_rows` respecting `project_id` and `include_merged`, `find_statedb_duplicates` matches incoming machine side-findings against all three tables via embeddings or BM25 FTS (not only `suggestion_box`), and `record_suggestion_box_duplicate` increments `payload["duplicate_count"]`, appends `payload["duplicate_sources"]`, preserves other payload keys, honors `request_id` idempotency, and refuses unknown/non-pending items or blank source, checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k statedb`.
5. `suggest_with_dedup` returns `SuggestOutcome` and `clutch box suggest` behaves identically to today when `config.index.embed` is unset (filing without invoking `exec_`), shows near-duplicate candidates without filing a new message when `config.index.embed` matches a pending message above threshold (not silently merging or filing), degrades gracefully to filing via `suggest` (preserving the `embed_failed:` finding in `SuggestOutcome.findings`) when `config.index.embed` is configured but fails (e.g. non-zero exit), increments the target message's `duplicate_count` and links its source when `--duplicate-of <box_id>` is passed, bypasses the candidate check when `--force` is passed, and refuses `--duplicate-of` combined with `--force` or out-of-range `--threshold` with exit 2, checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k suggest_cli`.
6. `sweep_duplicates` and `sweep_statedb_duplicates` group near-duplicate pending backlog messages under the earliest matching canonical message without mutating state when `apply=False`, and when `apply=True` increment the canonical message's duplicate count with `source=f"sweep:{dup_id}"` and decline each duplicate with `reason_code="already-covered"` and `link=f"duplicate-{canonical_id}"` (using `Box.record_verdict`/`Box.resolve` for file boxes and `StateDB.resolve_suggestion_box_item` for `StateDB`, not declining the canonical message or double-counting), checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k sweep`.
7. `clutch/triage.py::_settle_pass` includes `duplicate_count` and `duplicate_sources` in the JSON `message` block passed to Triage (verified with a non-zero `duplicate_count=2, duplicate_sources=["run-1", "run-2"]` message by `-k triage_duplicate_count`) while keeping `SimpleNamespace`-based triage tests and existing box/statedb/CLI/help tests green, checked by `./dev.py test tests/unit/test_box_suggest_dedup.py -k triage_duplicate_count` and `./dev.py test tests/unit/test_suggest_box.py tests/unit/test_triage_neighbors_block.py tests/unit/test_main_box_group.py tests/unit/test_main_help.py tests/unit/test_statedb.py tests/unit/test_box_decline_reason_codes.py tests/unit/test_index_neighbors.py`.
8. `clutch/docs/host-running.md`, `docs/how-clutch-works.md` (`2.1 Verbs`, `9.1 Messages`, `9.2 Triage`), and `README.md` document `box suggest` near-duplicate detection (`--duplicate-of`, `--force`, `--threshold`), `StateDB` dedup across `impromptu_rows`, `roadmap_rows`, and `suggestion_box`, `duplicate_count`/`duplicate_sources` reaching Triage, and backlog sweep, verified by reading `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, and `README.md`.

## Verification
```
./dev.py test tests/unit/test_box_suggest_dedup.py tests/unit/test_suggest_box.py tests/unit/test_triage_neighbors_block.py tests/unit/test_main_box_group.py tests/unit/test_main_help.py tests/unit/test_statedb.py tests/unit/test_box_decline_reason_codes.py tests/unit/test_index_neighbors.py
```

## Definition of rejected
The branch is rejected if `clutch box suggest` changes behavior when `config.index.embed` is unset, if near-duplicates are silently merged without explicit `--duplicate-of` or `apply=True` sweep, if `StateDB` changes `SCHEMA_VERSION` or fails to match against all three tables (`impromptu_rows`, `roadmap_rows`, `suggestion_box`), if any test in `tests/unit/test_box_suggest_dedup.py` touches real repo files/processes/network or adds code to any of the 7 hot test files, or if any file outside `## Scope fence` is modified.

## Time budget
- expected: 15m
- stuck: 30m
