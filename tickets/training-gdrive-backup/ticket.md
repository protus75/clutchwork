---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/training-backup-plan.md
- clutch/training.py::render
- clutch/training.py::index_files
- clutch/config.py::TrainingData
- clutch/config.py::Config
- clutch/git.py::Git
- clutch/statedb.py::default_data_dir
- clutch/evidence/store.py::EvidenceStore
- clutch/__main__.py::_command
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- pyproject.toml
- clutch/docs/host-running.md
- clutch/docs/host-contract.md#Complete field inventory
- clutch/docs/host-training.md
- docs/how-clutch-works.md#2.1 Verbs
- README.md
- tests/unit/test_main_help.py
- tests/unit/test_host_running.py
- tests/unit/test_readme.py
- tests/integration/test_host_contract.py::test_host_contract_schema_coverage
- tests/integration/test_engine_text_verbs.py

## Goal / Why
Deliver `docs/roadmap.md` row 252 (`training-gdrive-backup` from `docs/training-backup-plan.md`): add the `clutch backup` CLI group (`install`, `setup`, `probe`, `run [--evidence] [--dry-run] [--data-dir PATH]`), the `rclone-bin` argv wrapper (`clutch/rclone.py`), the `backup` config block (`clutch/config.py`), the `clutchwork[backup]` optional dependency (`pyproject.toml`), and the append-only, deduplicated, clone-safe Google Drive backup engine (`clutch/backup.py`) that backs up training exports and optional raw `--evidence` blobs and call records from `~/.local/share/clutch/` (or checkout `state_dir`) partitioned by `project_id`.

Today training exports and evidence live only on the local machine; operators have no clutch verb to install or configure `rclone-bin`, verify Drive access, or upload deduplicated append-only training records and evidence without risking overwrites or clashes across multiple clones.

## Boundary contract
### Rclone argv wrapper (`clutch/rclone.py`)
- disposition: create
- owner: clutch/rclone.py
- consumers: `clutch/backup.py`, `clutch/__main__.py`, `tests/unit/test_backup.py`
- closest existing: `clutch/git.py::Git`
- earning reason: `clutch/git.py::Git` wraps the `git` CLI; `rclone` is a separate external binary boundary requiring its own pure argv-list wrapper over `ProcessExec` (no `shell=True`), `rclone_bin` resolution with `PATH` fallback, `--config` isolation, and immutable/no-overwrite `copyto` semantics that unit tests drive through `FakeExec`.
- observable change: Create `clutch/rclone.py` exposing `RcloneError`, `RcloneNotFound`, `resolve_rclone_binary(*, finder=None, which=shutil.which) -> str`, and `Rclone(exec_, config_path, env, binary=None, cwd=None, timeout=300.0)` with async methods `version()`, `reconnect(remote_name)`, `mkdir(remote_path)`, `lsd(remote_path)`, `lsf(remote_path, *, files_only=True)`, `cat(remote_path)`, and `copyto(local_path, remote_path, *, immutable=True, ignore_existing=True)`. Every subprocess call uses an argv list through `ProcessExec`; `RcloneNotFound` directs the operator to `clutch backup install` or `clutchwork[backup]`; `copyto` never deletes, renames, or overwrites remote files.
- compatibility: Purely additive module; no existing module or test is affected.
- acceptance: `Rclone` builds exact argv lists with `--config`, passes `--immutable` and `--ignore-existing` on `copyto`, raises `RcloneNotFound` when neither `rclone_bin` nor `PATH` supplies `rclone`, and raises `RcloneError` on non-zero exit without leaking secrets.
- tests: `tests/unit/test_backup.py`
- post-merge source of truth: `clutch/rclone.py`

### Backup orchestration (`clutch/backup.py`)
- disposition: create
- owner: clutch/backup.py
- consumers: `clutch/__main__.py`, `tests/unit/test_backup.py`
- closest existing: `clutch/training.py::render`, `clutch/evidence/store.py::EvidenceStore`
- earning reason: `clutch/training.py` renders training records from evidence and git commits, and `EvidenceStore` stores local blobs and calls; off-machine backup adds a distinct storage and transport boundary (project partitioning, per-clone identity, cross-run record deduplication, batch-before-index crash-safe uploads, and optional evidence blob/call upload) that composes both without coupling `training.py` to `rclone`.
- observable change: Create `clutch/backup.py` exposing `BackupError(message, paved_road)`, `default_rclone_config(env=None, home=None) -> Path`, `parse_remote_spec(remote_spec) -> tuple[str, str]`, `resolve_project_id(repo, *, origin_url=None, override=None, db_project_id=None, db_slug=None) -> str`, `lookup_db_project(data_dir, repo, *, connect=duckdb.connect) -> tuple[str | None, str | None]`, `clone_state_dir(data_dir, project_id, repo) -> Path`, `load_or_create_clone_id(clone_dir, fs, *, generate=...) -> str`, `record_key(clone_id, record) -> str`, `upsert_drive_config(config_path, remote_name, client_id, client_secret, fs, *, chmod=os.chmod) -> None`, `load_known_keys(clone_dir, remote_index_dir, rclone, fs) -> set[str]`, `install_rclone(...) -> str`, `setup_backup(...) -> dict`, `probe_backup(...) -> dict`, and `run_backup(...) -> dict`.
- compatibility: Purely additive module; reuses `clutch/training.py::render` and `clutch/evidence/store.py::EvidenceStore` without modifying either.
- acceptance: Repeated `run_backup` calls with no new records upload zero batches; adding extra fields to a rendered record body does not change `record_key` or cause a duplicate upload; two clones of the same repo get distinct `clone_id`s and write under separate `clones/<clone-id>/` remote paths; batch files upload strictly before their index files; missing local index cache rebuilds from remote `index/*.txt`; `--dry-run` performs zero uploads and writes no local index/marker; `--evidence` uploads content-addressed blobs with `--ignore-existing` and per-clone call records with `--immutable --ignore-existing` (counting and skipping immutable conflicts rather than overwriting); `setup_backup` writes `client_secret` only to the config file with `0o600` permissions and never passes it in argv.
- tests: `tests/unit/test_backup.py`
- post-merge source of truth: `clutch/backup.py`

### Backup configuration (`clutch/config.py`, `clutch/docs/host-contract.md`, `pyproject.toml`)
- disposition: extend
- owner: clutch/config.py, clutch/docs/host-contract.md, pyproject.toml
- consumers: `clutch/__main__.py`, `clutch/backup.py`, `tests/integration/test_host_contract.py`, `tests/integration/test_backup_packaging.py`
- observable change: Add `Backup(StrictModel)` (`remote: NonBlank = "gdrive:clutch-training"`, `project: NonBlank | None = None`, `rclone_config: PathField | None = None`) and `backup: Backup = Backup()` on `Config` in `clutch/config.py`, resolving a relative `rclone_config` against `base` (after `.expanduser()`) in `Config._resolve_paths`; add `backup` to `Config.defaults` and a `Backup` block to `config-fields` in `clutch/docs/host-contract.md`; add `backup = ["rclone-bin"]` under `[project.optional-dependencies]` in `pyproject.toml`.
- compatibility: `backup` is optional with defaults, so all existing `config.yaml` files remain valid and explicit `null` remains refused.
- acceptance: `Config().backup` defaults to `Backup(remote="gdrive:clutch-training", project=None, rclone_config=None)`, invalid/blank/null/unknown keys are refused, `pyproject.toml` declares the `backup` extra, and `clutch/docs/host-contract.md` `config-fields` matches `Config` and `Backup`.
- tests: `tests/unit/test_backup.py`, `tests/integration/test_backup_packaging.py`
- post-merge source of truth: `clutch/config.py`, `clutch/docs/host-contract.md`, `pyproject.toml`

### Git remote URL lookup (`clutch/git.py`)
- disposition: extend
- owner: clutch/git.py
- consumers: `clutch/backup.py`, `tests/unit/test_backup.py`
- observable change: Add `async def remote_url(self, dir: Path, name: str = "origin") -> str | None` on `Git` using `await self._call(dir, "remote", "get-url", name)`, returning `out.strip() or None` when `rc == 0` and `None` otherwise.
- compatibility: Purely additive method on `Git`; all existing methods remain unchanged.
- acceptance: `Git.remote_url` returns the trimmed URL on exit 0 and `None` on non-zero exit or blank output.
- tests: `tests/unit/test_backup.py`
- post-merge source of truth: `clutch/git.py`

### Backup CLI group and command docs (`clutch/__main__.py`, `clutch/docs/host-running.md`, `clutch/docs/host-training.md`, `docs/how-clutch-works.md`, `README.md`)
- disposition: extend
- owner: clutch/__main__.py, clutch/docs/host-running.md, clutch/docs/host-training.md, docs/how-clutch-works.md, README.md
- consumers: operators running `clutch backup install|setup|probe|run`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_engine_text_verbs.py`, `tests/integration/test_help.py`
- observable change: Add top-level `backup` group in `clutch/__main__.py` with `_command`-registered subcommands `install`, `setup`, `probe`, and `run` (`--evidence`, `--dry-run`, `--data-dir PATH`), plus `handle_backup()` wiring `clutch/backup.py` and `clutch/rclone.py` (with `install`, `setup`, and `probe` usable without `config.yaml`, and `run` requiring `config.yaml` and `training_data.enabled: true`). Document all four verbs in `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, `README.md`, and add a `## Google Drive backup` section to `clutch/docs/host-training.md`.
- compatibility: Purely additive CLI group; `clutch/help.py` covers only VS Code extension / dashboard surfaces so CLI-only `backup` verbs need no `clutch/help.py` entry.
- acceptance: `clutch backup install|setup|probe|run` parse, print help/examples, and execute through injected seams; `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`, and `tests/integration/test_engine_text_verbs.py` all pass.
- tests: `tests/unit/test_backup.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_engine_text_verbs.py`, `tests/integration/test_backup_packaging.py`
- post-merge source of truth: `clutch/__main__.py`, `clutch/docs/host-running.md`, `clutch/docs/host-training.md`

## Scope in / Scope out
In:
- `pyproject.toml`:
  - Add `backup = ["rclone-bin"]` under `[project.optional-dependencies]`. Nothing else changes in `pyproject.toml`.
- `clutch/config.py`:
  - Add `Backup(StrictModel)` with `remote: NonBlank = "gdrive:clutch-training"`, `project: NonBlank | None = None`, and `rclone_config: PathField | None = None`.
  - Add `backup: Backup = Backup()` to `Config`.
  - In `Config._resolve_paths`: if `self.backup.rclone_config is not None`, expand `~` via `.expanduser()` and resolve relative paths against `base` (`base / expanded`).
  - Nothing else changes in `clutch/config.py`.
- `clutch/git.py`:
  - Add `async def remote_url(self, dir: Path, name: str = "origin") -> str | None` on `Git`: calls `_, rc, out, _ = await self._call(dir, "remote", "get-url", name)` and returns `out.strip() or None` when `rc == 0`, else `None`.
  - Nothing else changes in `clutch/git.py`.
- `clutch/rclone.py`:
  - Create a pure argv-list wrapper over `ProcessExec` (no `shell=True`, no `dev.py` mentions, keep unit coverage >= 90%):
    - `RcloneError(Exception)` and `RcloneNotFound(RcloneError)`.
    - `resolve_rclone_binary(*, finder=None, which=shutil.which) -> str`: tries `finder()` (when provided) or `import rclone_bin; rclone_bin.get_rclone_path()` (handling `ImportError` / missing attr), then `which("rclone")`; if none returns a path, raises `RcloneNotFound("rclone binary not found; run `clutch backup install` or install `clutchwork[backup]`")`.
    - `Rclone(exec_: ProcessExec, *, config_path: Path, env: Mapping[str, str], binary: str | Path | None = None, cwd: Path | None = None, timeout: float = 300.0)`:
      - Resolves `binary` via `resolve_rclone_binary` when `None`.
      - `_run(*args: str, with_config: bool = True) -> str`: invokes `await self.exec_.run([str(binary), *(["--config", str(self.config_path)] if with_config else []), *args], cwd=self.cwd or Path.cwd(), env=dict(self.env), timeout=self.timeout)`, translating `ExecutableNotFound` into `RcloneNotFound` and non-zero `rc` into `RcloneError`.
      - `version() -> str`, `reconnect(remote_name: str) -> str`, `mkdir(remote_path: str) -> None`, `lsd(remote_path: str) -> list[str]`, `lsf(remote_path: str, *, files_only: bool = True) -> list[str]`, `cat(remote_path: str) -> bytes`, `copyto(local_path: Path, remote_path: str, *, immutable: bool = True, ignore_existing: bool = True) -> None`.
- `clutch/backup.py`:
  - Create the append-only backup orchestration module (no `shell=True`, no `dev.py` mentions, all I/O through injected `fs`, `rclone`, `git`, `clock`, `connect`, `chmod` seams, keep unit coverage >= 90%):
    - `BackupError(Exception)` storing `self.message` and `self.paved_road`.
    - `default_rclone_config(env=None, home=None) -> Path`: `($XDG_CONFIG_HOME or <home>/.config) / "clutch" / "rclone.conf"`.
    - `parse_remote_spec(remote_spec: str) -> tuple[str, str]`: splits on first `:`; refuses missing `:`, blank remote name, or whitespace in remote name with `BackupError`.
    - `resolve_project_id(repo: Path, *, origin_url: str | None = None, override: str | None = None, db_project_id: str | None = None, db_slug: str | None = None) -> str`: validates and returns `override` (refusing blank, `/`, `\`, or `..` segments), else `<repo.name>-<sha256(origin_url.strip())[:8]>` when `origin_url` is non-empty, else `<db_slug or repo.name>-<db_project_id[:8]>` when `db_project_id` is present, else `repo.name`.
    - `lookup_db_project(data_dir: Path, repo: Path, *, connect=duckdb.connect) -> tuple[str | None, str | None]`: read-only query of `data_dir / "state.duckdb"` `projects` table for `str(repo.resolve())`; returns `(None, None)` when DB is absent or unreadable.
    - `clone_state_dir(data_dir: Path, project_id: str, repo: Path) -> Path`: `data_dir / "backup" / project_id / "clones" / sha256(str(repo.resolve()))[:12]` so two clones of the same project on the same machine never share a `clone-id` or index cache.
    - `load_or_create_clone_id(clone_dir: Path, fs: FileSystem, *, generate=...) -> str`: reads `clone_dir / "clone-id"` if non-blank, else generates a 16-hex random ID and persists it via `fs.write`.
    - `record_key(clone_id: str, record: Mapping[str, Any]) -> str`: `sha256(json.dumps([clone_id, record["kind"], sorted(record["call_keys"]), record["label"]], separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()` — body excluded so re-exports adding fields never duplicate.
    - `upsert_drive_config(config_path: Path, remote_name: str, client_id: str, client_secret: str, fs: FileSystem, *, chmod=os.chmod) -> None`: updates `[remote_name]` with `type = drive`, `scope = drive.file`, `client_id`, `client_secret` via `fs.write` and applies `chmod(config_path, 0o600)` when `chmod is not None` and the file exists on disk. Never passes `client_secret` on any argv.
    - `load_known_keys(clone_dir: Path, remote_index_dir: str, rclone: Rclone, fs: FileSystem) -> set[str]`: reads local `clone_dir / "index-cache.txt"`; when missing, lists `remote_index_dir` via `rclone.lsf` (empty set if remote dir does not yet exist), fetches each `*.txt` via `rclone.cat`, unions non-empty keys, persists `index-cache.txt` via `fs.write`, and returns the set.
    - `install_rclone(exec_, *, env, cwd, python_executable=sys.executable, finder=None, which=shutil.which) -> str`: runs `["uv", "pip", "install", "--python", python_executable, "rclone-bin"]` via `exec_.run`, then resolves and returns `await rclone.version()`.
    - `setup_backup(rclone, *, remote_spec, client_id, client_secret, fs, chmod=os.chmod) -> dict`: validates `remote_spec` and non-blank credentials, writes drive config via `upsert_drive_config`, runs `await rclone.reconnect(remote_name)`, calls `await rclone.mkdir(remote_spec)` and `await rclone.lsd(remote_spec)`, and returns `{remote, config_path, verified: True}`.
    - `probe_backup(rclone, *, remote_spec, exists=Path.exists) -> dict`: verifies `rclone.version()`, verifies `exists(rclone.config_path)` (else raises `BackupError` directing to `clutch backup setup`), verifies `mkdir` + `lsd` on `remote_spec`, returns `{version, config_path, remote, ok: True}`.
    - `run_backup(*, store, git, repo, redactor, config, rclone, fs, data_dir, clock, evidence=False, dry_run=False, kinds=..., box_messages=(), index=None, staging_dir=None, db_lookup=lookup_db_project) -> dict`:
      - Resolves `project_id`, `clone_dir`, `clone_id`, and remote paths under `<remote_spec>/<project_id>/`.
      - Calls `training.render(...)` to build scrubbed training records across all kinds.
      - Loads `known_keys` via `load_known_keys`, filters out already-uploaded keys (and in-run duplicates), counts `new_records` and `skipped_records`.
      - If `new_records > 0` and `not dry_run`: writes `<batch>.jsonl` and `<batch>.txt` in `staging_dir` (default `clone_dir / "staging"`), uploads batch to `clones/<clone-id>/records/<batch>.jsonl` FIRST with `copyto(..., immutable=True, ignore_existing=True)`, THEN uploads index to `clones/<clone-id>/index/<batch>.txt` with `copyto(..., immutable=True, ignore_existing=True)`, updates `clone_dir / "index-cache.txt"`, and removes the staging files.
      - If `evidence`: walks `store.root / "blobs"` (`<prefix>/<sha256>`) and uploads each blob to `<base>/evidence/blobs/<sha256>` with `immutable=False, ignore_existing=True` (unless `dry_run`); walks `store.root / "calls"` (`<entry>/{start.json,end.json,normalized/*.json}`) and uploads each file to `<base>/evidence/clones/<clone-id>/calls/<rel>` with `immutable=True, ignore_existing=True` (unless `dry_run`), counting and skipping immutable conflicts rather than overwriting.
      - Writes `clone_dir / "last-backup.json"` when `not dry_run`, and returns summary dict (`project_id`, `clone_id`, `remote_path`, `dry_run`, `new_records`, `skipped_records`, `blobs_uploaded`, `calls_uploaded`, `skipped_calls`, `bytes_uploaded`).
- `clutch/__main__.py`:
  - Add top-level `backup` group in `_parser()` with `_command`-registered subcommands `install`, `setup` (`--remote`, `--rclone-config`), `probe` (`--remote`, `--rclone-config`), and `run` (`--evidence`, `--dry-run`, `--data-dir PATH`), each with complete `summary`, `does`, `reads`, `writes`, `lock`, `exits`, and parseable `examples`.
  - Add `handle_backup()` in `main(...)`:
    - `backup install`, `backup setup`, and `backup probe` run without requiring `config.yaml` (reading `config.backup` defaults if `config.yaml` exists and loads, else `Backup()` defaults; `setup` prompts interactively for client ID and client secret via `terminal` / `getpass`, refusing non-interactive stdin unless `terminal` is injected, and never accepts client secret as a CLI flag).
    - `backup run` loads `config.yaml`, enforces `config.training_data.require_enabled()`, chooses `data_dir` from `--data-dir` or `default_data_dir(env)` (using `EvidenceStore(data_dir, ...)` when `(data_dir / "evidence").is_dir()`, else `config.state_dir`), runs `backup.run_backup(...)`, prints summary counts and remote path, and returns 0 (or exit 2 on `BackupError` / `RcloneError` / `ConfigError`).
  - Handle `BackupError` and `RcloneError` in `main(...)`'s refusal handler so they print `clutch backup: <message> -- <paved_road>` and exit 2.
  - Nothing else changes in `clutch/__main__.py`.
- Documentation updates (do not hand-edit `clutch:meta` headers; Check refreshes them):
  - `clutch/docs/host-running.md`: add `backup install`, `backup setup`, `backup probe`, and `backup run` rows to the verb table (matching `_parser()` for `tests/unit/test_host_running.py::test_verb_table_matches_parser`, with zero `dev.py` mentions).
  - `clutch/docs/host-contract.md`: add `backup: {remote: gdrive:clutch-training, project: null, rclone_config: null}` under `Config.defaults` and a `Backup:` block (`required: []`, `defaults: {remote: gdrive:clutch-training, project: unset, rclone_config: unset}`) in `config-fields` so `tests/integration/test_host_contract.py::test_host_contract_schema_coverage` passes.
  - `clutch/docs/host-training.md`: add a `## Google Drive backup` section covering `clutch backup install|setup|probe|run`, `--evidence`, `--dry-run`, Drive folder layout, `drive.file` scope (changing OAuth clients re-uploads), and secret/redaction handling (zero `dev.py` mentions).
  - `docs/how-clutch-works.md`: add `backup install`, `backup setup`, `backup probe`, and `backup run` rows to section `2.1 Verbs`.
  - `README.md`: add `uv run clutch backup install|setup|probe|run` entries above `## Developing clutch` (using only `uv run clutch backup ...` so `tests/unit/test_readme.py` passes).
- Create `tests/unit/test_backup.py` (unit tests using `tmp_path` and in-memory fakes only; zero real subprocesses, network calls, or repo file reads):
  - `Backup` config defaults, explicit values, `rclone_config` resolution, and refusal of blank/null/unknown keys.
  - `Git.remote_url` returning trimmed URL on rc 0 and `None` on non-zero rc / empty output via `FakeExec`.
  - `Rclone` argv construction (`--config`, `--immutable`, `--ignore-existing`), `resolve_rclone_binary` (`rclone_bin` finder -> `which` fallback -> `RcloneNotFound`), and `RcloneError` on non-zero exit.
  - `resolve_project_id` precedence (`override` -> `origin_url` hash -> `db_project_id` -> `repo.name`), invalid override refusal, and `clone_state_dir` isolation for two clones of the same repo.
  - `record_key` stability when extra body fields are added, and distinctness across clones.
  - `upsert_drive_config` writing `[remote]` with `scope = drive.file` and `0o600` chmod without placing `client_secret` in any argv.
  - `install_rclone`, `setup_backup`, and `probe_backup` success and refusal paths (missing config, unreachable remote, `uv` failure).
  - `run_backup`:
    - First run uploads batch `.jsonl` strictly BEFORE index `.txt` (verified by recorded call order), updates `index-cache.txt` and `last-backup.json`.
    - Second run with no new records (and even when extra fields are added to rendered records) uploads zero files and reports all records as skipped.
    - Missing local `index-cache.txt` rebuilds known keys from remote `index/*.txt` via `lsf` + `cat` and skips already-uploaded records.
    - Two clones of the same repo get distinct `clone_id`s and upload to disjoint `clones/<clone-id>/` remote paths.
    - `--dry-run` performs zero `copyto` calls and writes no `index-cache.txt` or `last-backup.json`.
    - `--evidence` uploads blobs to `evidence/blobs/<sha256>` with `--ignore-existing` (no `--immutable`) and calls to `evidence/clones/<clone-id>/calls/...` with `--immutable --ignore-existing`, counting and skipping immutable conflicts rather than failing or overwriting.
  - CLI parsing and dispatch in `clutch/__main__.py` for `backup install`, `backup setup`, `backup probe`, and `backup run` (both success exit 0 and refusal exit 2).
- Create `tests/integration/test_backup_packaging.py` (read-only repo-file checks anchored on `Path(__file__).resolve().parents[2]`, zero disk writes or subprocesses):
  - Asserts `pyproject.toml` declares `backup = ["rclone-bin"]` under `[project.optional-dependencies]`.
  - Asserts `clutch/docs/host-contract.md` `config-fields` YAML block includes `backup` under `Config.defaults` and a matching `Backup` model block matching `clutch.config.Backup.model_fields`.
  - Asserts `clutch/docs/host-training.md` includes `## Google Drive backup` documenting `clutch backup` verbs and `drive.file`.

Out:
- Restore / merge verb (`clutch backup pull`) — explicitly out of scope in `docs/training-backup-plan.md` ("Not in scope").
- Scheduled/automatic backups — explicitly out of scope in `docs/training-backup-plan.md`.
- `host doctor` backup row and `view status` last-backup line — not requested by `docs/roadmap.md` row 252 (`clutch backup install|setup|probe|run`); untouched so existing `test_doctor_overdue.py` and `test_doctor.py` exact-output assertions remain unchanged.
- `clutch/index.py`, `clutch/fold.py`, `clutch/training.py`, `clutch/evidence/store.py`, and any hot test files (`tests/integration/test_cli.py`, etc.).

## Scope fence
- pyproject.toml
- clutch/config.py
- clutch/git.py
- clutch/rclone.py
- clutch/backup.py
- clutch/__main__.py
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- clutch/docs/host-training.md
- docs/how-clutch-works.md
- README.md
- tests/unit/test_backup.py
- tests/integration/test_backup_packaging.py

## Acceptance criteria
1. `pyproject.toml` declares `backup = ["rclone-bin"]` under `[project.optional-dependencies]` (not omitted or misspelled), verified by `./dev.py test tests/integration/test_backup_packaging.py`.
2. `clutch/config.py` defines `Backup` with defaults `remote="gdrive:clutch-training"`, `project=None`, `rclone_config=None`, refuses blank/null/unknown keys (not silently accepting them), and `clutch/docs/host-contract.md` `config-fields` matches `Config` and `Backup`, verified by `./dev.py test tests/unit/test_backup.py tests/integration/test_backup_packaging.py`.
3. `clutch/rclone.py` runs `rclone` strictly via argv lists through `ProcessExec` (never `shell=True`), resolves `rclone_bin` before `PATH`, raises `RcloneNotFound` with a paved road naming `clutch backup install` when absent (not a raw `FileNotFoundError`), and passes `--immutable` and `--ignore-existing` on `copyto`, verified by `./dev.py test tests/unit/test_backup.py`.
4. `clutch/backup.py` partitions backups by `project_id` and per-clone `clone_id` so two clones of the same repo never share a `clones/<clone-id>/` remote path, computes `record_key` without the record body so repeated runs or extra body fields upload zero duplicates, rebuilds a missing local index cache from remote `index/*.txt`, uploads each batch `.jsonl` strictly before its index `.txt`, performs zero uploads or state writes on `--dry-run`, uploads `--evidence` blobs with `--ignore-existing` and per-clone call records with `--immutable --ignore-existing` (skipping immutable conflicts instead of overwriting), and writes `client_secret` only to the rclone config file (never on argv), verified by `./dev.py test tests/unit/test_backup.py`.
5. `clutch backup install|setup|probe|run` parse, print complete help and parseable examples, exit 0 on success and exit 2 with `clutch backup: ... -- ...` on refusal, and keep `clutch/` free of `dev.py` references, verified by `./dev.py test tests/unit/test_backup.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_backup_packaging.py`.

## Verification
```
./dev.py test tests/unit/test_backup.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_backup_packaging.py
```

## Definition of rejected
- Any `shell=True` or shell-assembled command in `clutch/rclone.py` or `clutch/backup.py`.
- Passing OAuth `client_secret` or token on any command-line argv, or writing rclone credentials into the repository checkout.
- Uploading an index file before its matching batch file, or using an rclone verb/flag that deletes, renames, or overwrites remote files.
- Any mention of `dev.py` under `clutch/` or any failing test in `test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_help.py`, `test_host_contract.py`, or `test_backup_packaging.py`.
- Editing any file outside `## Scope fence` or adding tests to a hot test file.

## Time budget
- expected: 15m
- stuck: 30m
