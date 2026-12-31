---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- evidence-envelope
- multi-project-parallel-dispatch-merge

## Context
- docs/document-agent/plan.md#3. Surfaces and isolation
- docs/CLUTCH_FEEDBACK.md#4.1 Derived Render Artifacts
- docs/evidence-trail-plan.md#2. Envelope schema
- clutch/seams.py::FileSystem
- clutch/seams.py::LocalFileSystem
- clutch/llm.py::LLMRequest
- clutch/evidence/schema.py::Process
- clutch/evidence/schema.py::Start
- clutch/providers.py::WRITING_SURFACES
- clutch/providers.py::CliAdapter.invoke
- clutch/driver.py::LlmStage
- clutch/driver.py::Driver.run
- clutch/driver.py::Driver.run_panel
- clutch/driver.py::Driver._run
- tests/fakes.py::FakeFileSystem
- docs/how-clutch-works.md#10.4 Evidence records
- tests/unit/test_evidence_envelope.py::Rig
- test-gate.toml

## Goal / Why
Deliver release `0.9.0` roadmap row 77 (`isolated-readonly-call`): add an isolated read-only call mode for LLM requests so document-agent panelists, synthesizers, and auditors run in a fresh scratch working directory containing only their declared input files and hashed Stage 0 derived render artifacts, with no repository access, no conduct file (`CLAUDE.md` / `AGENTS.md`), and an evidence record carrying `process.isolated: true`, `process.conduct_file: null`, `repo: null`, and `isolated_inputs` blob references.

Today every non-writing provider call runs with `cwd` set to the repository checkout, exposing the full repository and its conduct file (`CLAUDE.md` or `AGENTS.md`) and recording `isolated: false` with git tree hashes. Document-agent review lenses (`doc-review-runner`) require isolation as a property of the call—not just the prompt—so panelists cannot browse the repository or prior reviews, and so Stage 0 derived render artifacts (built HTML, screenshots, mechanical facts JSON) can be staged with verified SHA-256 hashes and preserved in the evidence store after the scratch directory is removed.

## Boundary contract
### Isolated input declaration and request contract (`clutch/llm.py`)
- disposition: extend
- owner: clutch/llm.py
- consumers: `clutch/driver.py`, `clutch/providers.py`, upcoming `doc-review-runner` and document-agent surfaces, and unit/integration tests
- observable change: Define closed constant `CONDUCT_FILE_BASENAMES = frozenset({"claude.md", "agents.md"})` and frozen dataclass `IsolatedInput(rel_path, content, kind="input", sha256=None)` in `clutch/llm.py` (no import from `clutch/providers.py`) with `digest` property (`sha256:<64 hex>`) and strict validation (non-empty relative POSIX file path without leading/trailing slash, backslash, NUL, or empty/`.`/`..` segments; refuses basenames whose `.lower()` is in `CONDUCT_FILE_BASENAMES`; requires `bytes` content and `kind` in `{"input", "render_artifact"}`; verifies optional `sha256` format and content digest fail-closed). Extend `LLMRequest` with defaulted fields `isolated: bool = False` and `isolated_inputs: tuple[IsolatedInput, ...] = ()`, refusing non-bool `isolated`, `isolated=True` with non-None `worktree`, `isolated_inputs` when `isolated=False`, non-tuple or non-`IsolatedInput` entries, duplicate `rel_path`, and file/directory prefix collisions.
- compatibility: Purely additive defaulted fields on `LLMRequest`; all existing positional and keyword callers remain unchanged.
- acceptance: Valid inputs and hashed Stage 0 render artifacts construct cleanly; invalid paths, conduct files, hash mismatches, and conflicting request flags raise `ValueError`.
- tests: `tests/unit/test_isolated_readonly_call.py`
- post-merge source of truth: `clutch/llm.py`

### Filesystem directory cleanup seam (`clutch/seams.py`, `tests/fakes.py`)
- disposition: extend
- owner: clutch/seams.py
- consumers: `clutch/providers.py`, `tests/fakes.py`, unit and integration tests
- observable change: Add `rmtree(self, path: Path) -> None` to `FileSystem` Protocol, `LocalFileSystem` (`shutil.rmtree(path, ignore_errors=True)`), and `FakeFileSystem` (removing `path` and all nested files/directories under `path` while leaving siblings intact and acting as a no-op when absent).
- compatibility: Purely additive method implemented on both canonical `FileSystem` implementations (`LocalFileSystem` and `FakeFileSystem`) and inherited by all subclasses.
- acceptance: `rmtree` removes nested directory trees without affecting sibling paths and is idempotent on absent paths on both `LocalFileSystem` and `FakeFileSystem`.
- tests: `tests/unit/test_isolated_readonly_call.py`, `tests/integration/test_isolated_readonly_call.py`
- post-merge source of truth: `clutch/seams.py`, `tests/fakes.py`

### Isolated call execution and evidence envelope (`clutch/providers.py`, `clutch/evidence/schema.py`, `docs/how-clutch-works.md`)
- disposition: extend
- owner: clutch/providers.py
- consumers: `clutch/driver.py`, `clutch/evidence/store.py`, `clutch/llmeffect.py`, and evidence readers
- observable change: In `clutch/evidence/schema.py`, add `IsolatedInputRecord(path, kind, blob, bytes)` and optional defaulted `isolated_inputs: list[IsolatedInputRecord] | None = None` on `Start`. In `CliAdapter.invoke`, refuse `req.isolated and writes` with `ProviderSetupError`; when `req.isolated` is `True`, create a fresh scratch directory under `state_dir / "doc-scratch" / <uuid4 hex>` via `self._fs.mkdir`, stage every `IsolatedInput` via `self._fs.write` (redacting UTF-8 text with `self._redactor.scrub` and preserving non-UTF-8 binary bytes such as PNGs), run the CLI read-only (`writes=False`, preserving Claude's `--tools Read Grep Glob LS --permission-mode dontAsk` and Codex's `--sandbox read-only -c approval_policy=never`) with `cwd=scratch_dir`, skip all git commands, write `start.json` with `process.isolated=True`, `process.conduct_file=None`, `process.cwd=str(scratch_dir)`, `repo=None`, and `isolated_inputs` blob refs stored via `EvidenceStore.put_blob`, write `end.json` with `repo=None`, and always remove `scratch_dir` via `self._fs.rmtree` in `finally`. Update section `10.4 Evidence records` of `docs/how-clutch-works.md`.
- compatibility: Non-isolated calls (`req.isolated=False`) keep their exact existing behavior, git tree capture, `conduct_file`, and `start.json`/`end.json` shape (`isolated_inputs` omitted/None). Existing `clutch.evidence.call/1.0` records remain valid.
- acceptance: Both Claude and Codex isolated calls execute in the scratch directory with only declared files and hashed render artifacts visible, never invoke git, leave `repo: null` and `conduct_file: null` in evidence records, preserve staged inputs in the blob store, scrub configured secrets from UTF-8 inputs, and remove the scratch directory on both success and failure.
- tests: `tests/unit/test_isolated_readonly_call.py`, `tests/integration/test_isolated_readonly_call.py`, `tests/unit/test_evidence_envelope.py`, `tests/unit/test_evidence_schema.py`, `tests/integration/test_evidence_envelope.py`
- post-merge source of truth: `clutch/providers.py`, `clutch/evidence/schema.py`, `docs/how-clutch-works.md`

### Driver stage isolation propagation (`clutch/driver.py`)
- disposition: extend
- owner: clutch/driver.py
- consumers: Upcoming `doc-review-runner` and document-agent callers of `Driver.run` and `Driver.run_panel`
- observable change: Add `isolated: bool = False` to `LlmStage` and optional `isolated_inputs: Sequence[IsolatedInput] = ()` to `Driver.run`, `Driver.run_panel`, and `Driver._run`. Fail closed with `ValueError` before any LLM call when `isolated_inputs` is non-empty for a non-isolated stage or when `stage.isolated` is `True` for a surface in `WRITING_SURFACES`; otherwise pass `isolated=stage.isolated` and `isolated_inputs=tuple(isolated_inputs)` onto `LLMRequest`.
- compatibility: Purely additive defaulted parameter; all existing `LlmStage`, `Driver.run`, and `Driver.run_panel` callers remain unchanged.
- acceptance: `Driver.run` and `Driver.run_panel` forward `isolated` and `isolated_inputs` to `LLMRequest` for isolated read-only stages and refuse invalid combinations before invoking the LLM.
- tests: `tests/unit/test_isolated_readonly_call.py`
- post-merge source of truth: `clutch/driver.py`

## Scope in / Scope out
In:
- `clutch/seams.py`:
  - Add `def rmtree(self, path: Path) -> None: ...` to `FileSystem` Protocol.
  - Add `def rmtree(self, path: Path) -> None: shutil.rmtree(path, ignore_errors=True)` to `LocalFileSystem`.
  - Nothing else changes in `clutch/seams.py`.
- `tests/fakes.py`:
  - Add `def rmtree(self, path)` to `FakeFileSystem` that removes `path` and any entries in `self.files` or `self.directories` equal to `path` or having `path` in their `.parents`, leaving sibling paths untouched and succeeding as a no-op when `path` is absent.
  - Nothing else changes in `tests/fakes.py`.
- `clutch/llm.py`:
  - Define closed constant `CONDUCT_FILE_BASENAMES = frozenset({"claude.md", "agents.md"})` directly in `clutch/llm.py` (do not import from `clutch/providers.py`).
  - Add `IsolatedInput` frozen dataclass (`rel_path: str`, `content: bytes`, `kind: Literal["input", "render_artifact"] = "input"`, `sha256: str | None = None`) with `digest` property (`"sha256:" + hashlib.sha256(self.content).hexdigest()`) and fail-closed `__post_init__` validation:
    - `rel_path` must be a non-empty relative POSIX file path with no leading/trailing `/`, no `\`, no `\0`, and no empty, `.`, or `..` segments.
    - Refuse any `rel_path` whose final path segment lowercased is in `CONDUCT_FILE_BASENAMES` (case-insensitive conduct-file refusal).
    - `content` must be `bytes`; `kind` must be `"input"` or `"render_artifact"`.
    - When `sha256` is not `None`, it must match `sha256:[0-9a-f]{64}` and equal `self.digest`.
  - Add `isolated: bool = False` and `isolated_inputs: tuple[IsolatedInput, ...] = ()` to `LLMRequest` and validate in `__post_init__`:
    - `isolated` must be a `bool`.
    - `isolated=True` with `worktree is not None` raises `ValueError`.
    - `isolated_inputs` must be a tuple of `IsolatedInput` and requires `isolated=True`.
    - Reject duplicate `rel_path` and file/directory prefix collisions (such as `"a"` and `"a/b"`).
- `clutch/evidence/schema.py`:
  - Add `IsolatedInputRecord(Record)` with `path: str`, `kind: Literal["input", "render_artifact"]`, `blob: str`, `bytes: int`.
  - Add optional `isolated_inputs: list[IsolatedInputRecord] | None = None` to `Start`.
  - Keep `schema` at `"clutch.evidence.call/1.0"` and `extra="forbid"`.
- `clutch/providers.py`:
  - Import `IsolatedInput` from `clutch.llm` if needed for type annotations.
  - In `CliAdapter.invoke`:
    - If `req.isolated and writes`: raise `ProviderSetupError(f"surface {req.surface!r} writes the tree and cannot run isolated")`.
    - Move prompt write and scratch staging inside `try:` so `finally:` always cleans up both prompt/index files and `scratch_dir`.
    - When `req.isolated` is `True`:
      - Create `scratch_dir = self._config.state_dir / "doc-scratch" / uuid4().hex` via `self._fs.mkdir(scratch_dir)`.
      - For each `item` in `req.isolated_inputs`, redact UTF-8 bytes with `self._redactor.scrub` (passing non-UTF-8 binary bytes such as PNG screenshots through unchanged on `UnicodeDecodeError`), write to `scratch_dir / item.rel_path` via `self._fs.write`, and retain `(item, staged)` for evidence recording.
      - Set `cwd = scratch_dir`.
      - When `capture is not None`: do NOT call `capture.git.tree_id` or `capture.git.rev_parse`; record `process.isolated = True`, `process.conduct_file = None`, `process.cwd = str(scratch_dir)`, `repo = None`, and `isolated_inputs = [{"path": item.rel_path, "kind": item.kind, "blob": store.put_blob(staged), "bytes": len(staged)}, ...]` in `start.json`.
      - Keep `end.json` `repo = None` (already true since `writes` is `False`).
    - In `finally:`, if `scratch_dir is not None`, call `self._fs.rmtree(scratch_dir)`.
    - Non-isolated calls (`req.isolated=False`) remain completely unchanged.
- `clutch/driver.py`:
  - Import `IsolatedInput` from `clutch.llm`.
  - Add `isolated: bool = False` to `LlmStage`.
  - Add `isolated_inputs: Sequence[IsolatedInput] = ()` to `Driver.run`, `Driver.run_panel`, and `Driver._run`, forwarding it through `run` and `run_panel` into `_run`.
  - In `Driver._run`: before any watch/stage/LLM call, if `isolated_inputs` is non-empty and not `stage.isolated`, raise `ValueError("isolated_inputs requires stage.isolated=True")`; if `stage.isolated` and `stage.surface in WRITING_SURFACES`, raise `ValueError(f"surface {stage.surface!r} writes the tree and cannot run isolated")`.
  - Pass `isolated=stage.isolated` and `isolated_inputs=tuple(isolated_inputs)` to `LLMRequest(...)`.
- `docs/how-clutch-works.md`:
  - Update only section `10.4 Evidence records` (the `process` and `repo` bullets and a brief `isolated_inputs` bullet) to reflect that isolated read-only calls run in `<state_dir>/doc-scratch/<call>/` with `isolated: true`, `conduct_file: null`, `repo: null` (skipping git commands), and `isolated_inputs` blob references. Do not edit any other section (so concurrent doc-agent tickets editing section `2.1` or adding `## 15` merge cleanly in either order).
- `tests/unit/test_isolated_readonly_call.py` (new unit test file; `tmp_path` and in-memory fakes only; zero repo file reads, zero subprocesses, zero sockets):
  - Tests `IsolatedInput` and `LLMRequest` validation (valid inputs, valid hashed `render_artifact`, hash mismatch refusal, invalid `sha256` format, path traversal `..`, leading/trailing slash, backslash, NUL, provider conduct file basename refusal, duplicate path refusal, file/directory collision refusal, `isolated=True` with `worktree` refusal, `isolated_inputs` with `isolated=False` refusal).
  - Tests `LocalFileSystem.rmtree` (under `tmp_path`) and `FakeFileSystem.rmtree` (nested tree removal, sibling preservation, absent-path no-op).
  - Tests `CliAdapter.invoke` / `ProviderLLM` for both Claude and Codex with `isolated=True` and declared input + hashed binary Stage 0 render artifact (e.g. PNG bytes) + UTF-8 text containing a configured secret:
    - Proves `cwd` is under `state_dir / "doc-scratch"` and contains ONLY the declared staged files (repo files such as provider conduct files, a repo document, and `reviews/prior.md` in the checkout directory are absent from `cwd` and unreadable relative to `cwd`).
    - Proves Claude receives `--tools Read Grep Glob LS --permission-mode dontAsk` (no `bypassPermissions`) and Codex receives `--sandbox read-only -c approval_policy=never` (no `--dangerously-bypass-approvals-and-sandbox`).
    - Proves zero `git` invocations occur.
    - Proves `start.json` records `process.isolated is True`, `process.conduct_file is None`, `process.writes is False`, `process.cwd == str(scratch_dir)`, `repo is None`, and `isolated_inputs` with exact `path`, `kind`, `bytes`, and blob refs whose retrieved bytes match binary PNG bytes verbatim and have configured secrets redacted from UTF-8 inputs.
    - Proves `end.json` records `repo is None`.
    - Proves `scratch_dir` is completely removed after success AND after failure (`nonzero`, `timeout`, `cancel`, `spawn_error`).
    - Proves `req.isolated=True` on a writing surface (`implement`) is refused with `ProviderSetupError` before spawning.
  - Tests `Driver.run` and `Driver.run_panel` forwarding `stage.isolated` and `isolated_inputs` onto `LLMRequest` (including panel fan-out where every member receives the same isolated inputs), and fail-closed `ValueError` when `isolated_inputs` is passed to a non-isolated stage or `stage.isolated=True` is combined with `"implement"`.
- `tests/integration/test_isolated_readonly_call.py` (new read-only integration test; `CoreRig` + `FakeFileSystem` in-memory only; zero disk writes, no `REAL_IO_TESTS`):
  - Exercises an isolated read-only call through `ProviderLLM` + `llm_call` + `FakeFileSystem` with declared input and hashed render artifact, asserting `start.json` and `end.json` stay strictly in memory with `isolated: true`, `conduct_file: null`, `repo: null`, `isolated_inputs` blobs retrievable from `EvidenceStore`, and the `doc-scratch/<call>` directory cleaned out of `FakeFileSystem` after the call.

Out:
- `doc_review` surface, `clutch/specs/doc/lens.md`, stage runner, and accounting gate (deferred to `doc-review-runner`).
- Facet registry and `clutch doc facets` (deferred to `doc-facet-registry`).
- `docset.yaml` manifest and Stage 0 host command execution (deferred to `docset-manifest`).
- Any edits to `clutch/index.py`, `clutch/backup.py`, `clutch/fold.py`, `clutch/specs/ask/*`, `test-gate.toml`, `tests/integration/conftest.py`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).
- Any mention of `dev.py` anywhere under `clutch/`.

## Scope fence
- clutch/seams.py
- clutch/llm.py
- clutch/evidence/schema.py
- clutch/providers.py
- clutch/driver.py
- tests/fakes.py
- docs/how-clutch-works.md
- tests/unit/test_isolated_readonly_call.py
- tests/integration/test_isolated_readonly_call.py

## Acceptance criteria
1. `IsolatedInput` and `LLMRequest` in `clutch/llm.py` accept declared relative input files and hashed Stage 0 `render_artifact` entries (`sha256:<64 hex>` verified against content bytes) while refusing path traversal (`..`), absolute/backslash/NUL paths, conduct files (`CLAUDE.md`/`AGENTS.md`), hash mismatches, duplicate or colliding paths, `isolated=True` with a `worktree`, and `isolated_inputs` with `isolated=False` by raising `ValueError` (never silently accepting or normalizing bad inputs), checked by `./dev.py test tests/unit/test_isolated_readonly_call.py`.
2. Isolated calls through `ProviderLLM` / `CliAdapter.invoke` for both Claude and Codex run with `cwd` set to a fresh `<state_dir>/doc-scratch/<call>/` directory containing only the declared inputs and Stage 0 render artifacts (never the repo checkout, `CLAUDE.md`, `AGENTS.md`, or prior review files), keep read-only CLI flags (`--tools Read Grep Glob LS --permission-mode dontAsk` for Claude; `--sandbox read-only -c approval_policy=never` for Codex), refuse writing surfaces (`implement`) with `ProviderSetupError`, invoke zero `git` commands, and remove the scratch directory via `FileSystem.rmtree` on both success and failure (leaving no leftover entries under `doc-scratch/`), checked by `./dev.py test tests/unit/test_isolated_readonly_call.py`.
3. Evidence records for isolated calls validate under `clutch.evidence.call/1.0` with `process.isolated is True`, `process.conduct_file is None`, `process.writes is False`, `repo is None` in both `start.json` and `end.json`, and `start.json` `isolated_inputs` carrying each staged file's `path`, `kind`, `bytes`, and `EvidenceStore` blob ref (preserving binary render artifact bytes verbatim and scrubbing configured secrets from UTF-8 text inputs), while non-isolated calls retain their existing evidence envelope and git capture unchanged, checked by `./dev.py test tests/unit/test_isolated_readonly_call.py tests/unit/test_evidence_envelope.py tests/unit/test_evidence_schema.py tests/integration/test_isolated_readonly_call.py tests/integration/test_evidence_envelope.py`.
4. `Driver.run` and `Driver.run_panel` propagate `LlmStage.isolated` and `isolated_inputs` to `LLMRequest` (including across every panel member) and fail closed with `ValueError` before calling the LLM when `isolated_inputs` is passed to a non-isolated stage or `stage.isolated=True` is combined with a writing surface, while preserving `test_llm_request_subject.py` and `test_driver_panel_fanout.py`, checked by `./dev.py test tests/unit/test_isolated_readonly_call.py tests/unit/test_llm_request_subject.py tests/unit/test_driver_panel_fanout.py`.
5. `docs/how-clutch-works.md` section `10.4 Evidence records` accurately documents `isolated: true`, `conduct_file: null`, `repo: null`, `<state_dir>/doc-scratch/<call>/`, and `isolated_inputs`, and no file under `clutch/` mentions `dev.py`, checked by `./dev.py test tests/integration/test_engine_text_verbs.py` and review of `docs/how-clutch-works.md`.

## Verification
```
./dev.py test tests/unit/test_isolated_readonly_call.py tests/unit/test_evidence_envelope.py tests/unit/test_evidence_schema.py tests/unit/test_llm_request_subject.py tests/unit/test_driver_panel_fanout.py
./dev.py test tests/integration/test_isolated_readonly_call.py tests/integration/test_evidence_envelope.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- An isolated call runs in the repository checkout, exposes `CLAUDE.md`, `AGENTS.md`, or any undeclared repo file in its working directory, or grants write flags (`bypassPermissions` or `--dangerously-bypass-approvals-and-sandbox`).
- An isolated call runs any `git` command, records a non-null `repo` or non-null `conduct_file`, omits `isolated: true` or `isolated_inputs`, or leaves its `<state_dir>/doc-scratch/<call>/` directory behind after success or failure.
- A mismatched Stage 0 `sha256` hash, path traversal (`..`), conduct file input, or isolated writing surface (`implement`) is accepted instead of failing closed.
- Non-isolated call behavior, `start.json`/`end.json` schema compatibility, or existing evidence/driver tests regress, or `tests/unit/test_isolated_readonly_call.py` reads repo files or starts processes, or any file outside the scope fence is modified.

## Time budget
- expected: 12m
- stuck: 24m
