---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/training-backup-plan.md
- clutch/training.py::index_files
- clutch/index.py::index_dir
- clutch/config.py::TrainingData
- clutch/config.py::Config
- clutch/config.py::_find_null
- clutch/config.py::load_config
- clutch/git.py::Git._call
- tests/unit/test_git_fake.py
- tests/integration/test_git_fake_adoption.py
- clutch/statedb.py::default_data_dir
- clutch/evidence/store.py::EvidenceStore.__init__
- clutch/__main__.py::_command
- pyproject.toml
- clutch/docs/host-contract.md#Complete field inventory
- clutch/docs/host-training.md
- README.md#Observe and decide
- tests/unit/test_main_help.py
- tests/unit/test_host_running.py
- tests/unit/test_readme.py
- tests/unit/test_help.py::test_vocabularies_covered
- tests/integration/test_host_contract.py::inventory
- tests/integration/test_host_contract.py::test_host_contract_schema_coverage
- tests/integration/test_engine_text_verbs.py

## Goal / Why
Deliver `docs/roadmap.md` row 252 (`training-gdrive-backup` from `docs/training-backup-plan.md`): add the `clutch backup` CLI group (`install`, `setup`, `probe`, `run [--evidence] [--dry-run] [--data-dir PATH]`), the `rclone-bin` argv wrapper (`clutch/rclone.py`), the `backup` config block (`clutch/config.py`), the `clutchwork[backup]` optional dependency (`pyproject.toml`), and the append-only, deduplicated, clone-safe Google Drive backup engine (`clutch/backup.py`) that backs up training exports and optional raw `--evidence` blobs and call records from `~/.local/share/clutch/` (or an explicit `--data-dir`) partitioned by `project_id`.

Today training exports and evidence live only on the local machine; operators have no clutch verb to install or configure `rclone-bin`, verify Drive access, or upload deduplicated append-only training records and evidence without risking overwrites or clashes across multiple clones.

## Boundary contract
### Rclone argv wrapper (`clutch/rclone.py`)
- disposition: create
- owner: clutch/rclone.py
- consumers: `clutch/backup.py`, `clutch/__main__.py`, `tests/unit/test_backup.py`
- closest existing: `clutch/git.py::Git`
- earning reason: `clutch/git.py::Git` wraps the `git` CLI; `rclone` is a separate external binary boundary requiring its own pure argv-list wrapper over `ProcessExec` (no `shell=True`), `rclone_bin` resolution with `PATH` fallback, `--config` isolation, and immutable/no-overwrite `copyto` semantics that unit tests drive through `FakeExec`.
- observable change: Create `clutch/rclone.py` exposing `RcloneError`, `RcloneNotFound`, `resolve_rclone_binary(*, finder=None, which=shutil.which) -> str`, and `Rclone(exec_, *, config_path, env, binary=None, cwd=None, timeout=300.0)` with async methods `version()` (invoked without `--config`), `reconnect(remote_name)`, `mkdir(remote_path)`, `lsd(remote_path)`, `lsf(remote_path, *, files_only=True)`, `cat(remote_path)`, and `copyto(local_path, remote_path, *, immutable=True, ignore_existing=True)`. Every subprocess call uses an argv list through `ProcessExec`; `RcloneNotFound` directs the operator to `clutch backup install` or `clutchwork[backup]`; `copyto` never deletes, renames, or overwrites remote files.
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
- observable change: Create `clutch/backup.py` exposing `BackupError(message, paved_road)`, `default_rclone_config(env=None, home=None) -> Path`, `parse_remote_spec(remote_spec) -> tuple[str, str]`, `resolve_project_id(repo, *, origin_url=None, override=None, db_project_id=None, db_slug=None) -> str`, `lookup_db_project(data_dir, repo, *, connect=duckdb.connect) -> tuple[str | None, str | None]`, `clone_state_dir(data_dir, project_id, repo) -> Path`, `load_or_create_clone_id(clone_dir, fs, *, generate=..., persist=True) -> str`, `record_key(clone_id, record) -> str`, `upsert_drive_config(config_path, remote_name, client_id, client_secret, fs, *, chmod=os.chmod) -> None`, `load_known_keys(clone_dir, remote_index_dir, rclone, fs, *, persist=True) -> set[str]`, `install_rclone(...) -> str`, `setup_backup(...) -> dict`, `probe_backup(...) -> dict`, and `run_backup(...) -> dict`.
- compatibility: Purely additive module; reuses `clutch/training.py::render` and `clutch/evidence/store.py::EvidenceStore` without modifying either.
- acceptance: Repeated `run_backup` calls with no new records upload zero batches; adding extra fields to a rendered record body does not change `record_key` or cause a duplicate upload; two clones of the same repo get distinct `clone_id`s and write under separate `clones/<clone-id>/` remote paths; batch files upload strictly before their index files; missing local index cache rebuilds from remote `index/*.txt`; `--dry-run` performs zero uploads and zero local state writes (passes `persist=False` to `load_or_create_clone_id` and `load_known_keys`, and writes no `clone-id`, `index-cache.txt`, or `last-backup.json`); `--evidence` uploads content-addressed blobs with `--ignore-existing` and per-clone call records with `--immutable --ignore-existing` (counting and skipping immutable conflicts rather than overwriting); `setup_backup` writes `client_secret` only to the config file with `0o600` permissions and never passes it in argv.
- tests: `tests/unit/test_backup.py`
- post-merge source of truth: `clutch/backup.py`

### Backup configuration (`clutch/config.py`, `clutch/docs/host-contract.md`, `pyproject.toml`, `uv.lock`)
- disposition: extend
- owner: clutch/config.py, clutch/docs/host-contract.md, pyproject.toml, uv.lock
- consumers: `clutch/__main__.py`, `clutch/backup.py`, `tests/integration/test_host_contract.py`, `tests/integration/test_backup_packaging.py`
- observable change: Add `Backup(StrictModel)` (`remote: NonBlank = "gdrive:clutch-training"`, `project: NonBlank | None = None`, `rclone_config: PathField | None = None`) and `backup: Backup = Backup()` on `Config` in `clutch/config.py`, resolving a relative `rclone_config` against `base` (after `.expanduser()`) in `Config._resolve_paths`; add `backup` to `Config.defaults` and a `Backup` block to `config-fields` in `clutch/docs/host-contract.md`; add `backup = ["rclone-bin"]` under `[project.optional-dependencies]` in `pyproject.toml` and regenerate `uv.lock` in sync so unfrozen `uv run` in Check and Merge leaves a clean worktree. Explicit `null` at both top-level (`backup: null`) and nested (`backup.project: null`, `backup.rclone_config: null`) levels is refused by `clutch/config.py::load_config` via its recursive `_find_null(raw, "")` check before `Config.model_validate`.
- compatibility: `backup` is optional with defaults, so all existing `config.yaml` files remain valid and explicit `null` remains refused via `_find_null`.
- acceptance: `Config().backup` defaults to `Backup(remote="gdrive:clutch-training", project=None, rclone_config=None)`, blank/nested-null/unknown keys are refused with `ConfigError`, `pyproject.toml` declares the `backup` extra with `uv.lock` regenerated in sync, and `clutch/docs/host-contract.md` `config-fields` matches `Config` and `Backup` under `inventory()`.
- tests: `tests/unit/test_backup.py`, `tests/integration/test_backup_packaging.py`
- post-merge source of truth: `clutch/config.py`, `clutch/docs/host-contract.md`, `pyproject.toml`, `uv.lock`

### Git remote URL lookup (`clutch/git.py`, `tests/git_fake.py`)
- disposition: extend
- owner: clutch/git.py, tests/git_fake.py
- consumers: `clutch/backup.py`, `tests/unit/test_backup.py`, `tests/unit/test_git_fake.py`
- observable change: Add `async def remote_url(self, dir: Path, name: str = "origin") -> str | None` on `Git` using `await self._call(dir, "remote", "get-url", name)`, returning `out.strip() or None` when `rc == 0` and `None` otherwise; add matching `@_method(None)` `async def remote_url(self, dir: Path, name: str = "origin") -> str | None` on `GitFake` in `tests/git_fake.py` so `signatures(GitFake) == signatures(Git)` holds.
- compatibility: Purely additive method on `Git` and `GitFake`; all existing methods remain unchanged.
- acceptance: `Git.remote_url` returns the trimmed URL on exit 0 and `None` on non-zero exit or blank output; `tests/unit/test_git_fake.py` passes parity and `tests/integration/test_git_fake_adoption.py` passes with `tests/unit/test_backup.py` using `tests/git_fake.py::GitFake`.
- tests: `tests/unit/test_backup.py`, `tests/unit/test_git_fake.py`, `tests/integration/test_git_fake_adoption.py`
- post-merge source of truth: `clutch/git.py`, `tests/git_fake.py`

### Backup CLI group and command docs (`clutch/__main__.py`, `clutch/docs/host-running.md`, `clutch/docs/host-training.md`, `docs/how-clutch-works.md`, `README.md`)
- disposition: extend
- owner: clutch/__main__.py, clutch/docs/host-running.md, clutch/docs/host-training.md, docs/how-clutch-works.md, README.md
- consumers: operators running `clutch backup install|setup|probe|run`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_engine_text_verbs.py`
- observable change: Add top-level `backup` group in `clutch/__main__.py` with `_command`-registered subcommands `install`, `setup`, `probe`, and `run` (`--evidence`, `--dry-run`, `--data-dir PATH`), add `backup install|setup|probe` to the pre-`load_config` exemption in `main()`, add `"backup": handle_backup` to `handlers`, and wire `backup run` to `EvidenceStore(data_dir, ...)` (where `data_dir = args.data_dir or default_data_dir(env)`, with zero silent fallback to `config.state_dir`), `file_index = training.index_files(index.index_dir(repo, env=env), checkout.fs.size)`, and `box_messages = Box(config.state_dir / BOX_DIR, checkout.fs).messages()`. Document all four verbs in `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, `README.md`, and add a `## Google Drive backup` section to `clutch/docs/host-training.md`.
- compatibility: Purely additive CLI group; `clutch/help.py` covers only VS Code extension / dashboard surfaces (`tests/unit/test_help.py::test_vocabularies_covered` checks only extension vocabularies and `tests/integration/test_help.py` checks `vscode-clutchwork/package.json`), so CLI-only `backup` verbs need no `clutch/help.py` entry.
- acceptance: `clutch backup install|setup|probe|run` parse, print help/examples, execute through injected seams (`install|setup|probe` without `config.yaml`, `run` against `data_dir` without fallback), and `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_help.py`, `tests/integration/test_engine_text_verbs.py`, and `tests/integration/test_backup_packaging.py` all pass.
- tests: `tests/unit/test_backup.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_help.py`, `tests/integration/test_engine_text_verbs.py`, `tests/integration/test_backup_packaging.py`
- post-merge source of truth: `clutch/__main__.py`, `clutch/docs/host-running.md`, `clutch/docs/host-training.md`

## Scope in / Scope out
In:
- `pyproject.toml`:
  - Add `backup = ["rclone-bin"]` under `[project.optional-dependencies]`. Nothing else changes in `pyproject.toml`.
- `uv.lock`:
  - Regenerate and commit `uv.lock` alongside `pyproject.toml` when adding `backup = ["rclone-bin"]` so unfrozen `uv run` in Check and Merge leaves a clean worktree.
- `clutch/config.py`:
  - Add `Backup(StrictModel)` with `remote: NonBlank = "gdrive:clutch-training"`, `project: NonBlank | None = None`, and `rclone_config: PathField | None = None`.
  - Add `backup: Backup = Backup()` to `Config`.
  - In `Config._resolve_paths`: if `self.backup.rclone_config is not None`, expand `~` via `.expanduser()` and resolve relative paths against `base` (`base / expanded`).
  - Nested explicit `null` values (`backup: {project: null}`, `backup: {rclone_config: null}`) are already refused by `load_config`'s recursive `_find_null(raw, "")` check before `Config.model_validate` (same mechanism as `index.embed` and `report_inbox`).
  - Nothing else changes in `clutch/config.py`.
- `clutch/git.py`:
  - Add `async def remote_url(self, dir: Path, name: str = "origin") -> str | None` on `Git`: calls `_, rc, out, _ = await self._call(dir, "remote", "get-url", name)` and returns `out.strip() or None` when `rc == 0`, else `None`.
  - Nothing else changes in `clutch/git.py`.
- `tests/git_fake.py`:
  - Add `@_method(None)` `async def remote_url(self, dir: Path, name: str = "origin") -> str | None: pass` to `GitFake`, mirroring the existing `@_method(...)` signature and override pattern so `tests/unit/test_git_fake.py::test_parity_detects_added_method` passes.
  - Nothing else changes in `tests/git_fake.py`.
- `clutch/rclone.py`:
  - Create a pure argv-list wrapper over `ProcessExec` (no `shell=True`, no `dev.py` mentions, keep unit coverage >= 90%):
    - `RcloneError(Exception)` and `RcloneNotFound(RcloneError)`.
    - `resolve_rclone_binary(*, finder=None, which=shutil.which) -> str`: tries `finder()` (when provided) or `import rclone_bin; rclone_bin.get_rclone_path()` (handling `ImportError` / missing attr), then `which("rclone")`; if none returns a path, raises `RcloneNotFound("rclone binary not found; run `clutch backup install` or install `clutchwork[backup]`")`.
    - `Rclone(exec_: ProcessExec, *, config_path: Path, env: Mapping[str, str], binary: str | Path | None = None, cwd: Path | None = None, timeout: float = 300.0)`:
      - Resolves `binary` via `resolve_rclone_binary` when `None`.
      - `_run(*args: str, with_config: bool = True) -> str`: invokes `await self.exec_.run([str(binary), *(["--config", str(self.config_path)] if with_config else []), *args], cwd=self.cwd or Path.cwd(), env=dict(self.env), timeout=self.timeout)`, translating `ExecutableNotFound` into `RcloneNotFound` and non-zero `rc` into `RcloneError`.
      - `version() -> str` (calls `self._run("version", with_config=False)`), `reconnect(remote_name: str) -> str`, `mkdir(remote_path: str) -> None`, `lsd(remote_path: str) -> list[str]`, `lsf(remote_path: str, *, files_only: bool = True) -> list[str]`, `cat(remote_path: str) -> bytes`, `copyto(local_path: Path, remote_path: str, *, immutable: bool = True, ignore_existing: bool = True) -> None`.
- `clutch/backup.py`:
  - Create the append-only backup orchestration module (no `shell=True`, no `dev.py` mentions, all I/O through injected `fs`, `rclone`, `git`, `clock`, `connect`, `chmod` seams, keep unit coverage >= 90%):
    - `BackupError(Exception)` storing `self.message` and `self.paved_road`.
    - `default_rclone_config(env=None, home=None) -> Path`: `($XDG_CONFIG_HOME or <home>/.config) / "clutch" / "rclone.conf"`.
    - `parse_remote_spec(remote_spec: str) -> tuple[str, str]`: splits on first `:`; refuses missing `:`, blank remote name, or whitespace in remote name with `BackupError`.
    - `resolve_project_id(repo: Path, *, origin_url: str | None = None, override: str | None = None, db_project_id: str | None = None, db_slug: str | None = None) -> str`: validates and returns `override` (refusing blank, `/`, `\`, or `..` segments), else `<repo.name>-<sha256(origin_url.strip())[:8]>` when `origin_url` is non-empty, else `<db_slug or repo.name>-<db_project_id[:8]>` when `db_project_id` is present, else `repo.name`.
    - `lookup_db_project(data_dir: Path, repo: Path, *, connect=duckdb.connect) -> tuple[str | None, str | None]`: read-only query of `data_dir / "state.duckdb"` `projects` table for `str(repo.resolve())`; returns `(None, None)` when DB is absent or unreadable.
    - `clone_state_dir(data_dir: Path, project_id: str, repo: Path) -> Path`: `data_dir / "backup" / project_id / "clones" / sha256(str(repo.resolve()))[:12]` so two clones of the same project on the same machine never share a `clone-id` or index cache.
    - `load_or_create_clone_id(clone_dir: Path, fs: FileSystem, *, generate=..., persist: bool = True) -> str`: reads `clone_dir / "clone-id"` if non-blank, else generates a 16-hex random ID and persists it via `fs.write` only when `persist` is `True`.
    - `record_key(clone_id: str, record: Mapping[str, Any]) -> str`: `sha256(json.dumps([clone_id, record["kind"], sorted(record["call_keys"]), record["label"]], separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()` — body excluded so re-exports adding fields never duplicate.
    - `upsert_drive_config(config_path: Path, remote_name: str, client_id: str, client_secret: str, fs: FileSystem, *, chmod=os.chmod) -> None`: updates `[remote_name]` with `type = drive`, `scope = drive.file`, `client_id`, `client_secret` via `fs.write` and applies `chmod(config_path, 0o600)` when `chmod is not None` and the file exists on disk. Never passes `client_secret` on any argv.
    - `load_known_keys(clone_dir: Path, remote_index_dir: str, rclone: Rclone, fs: FileSystem, *, persist: bool = True) -> set[str]`: reads local `clone_dir / "index-cache.txt"`; when missing, lists `remote_index_dir` via `rclone.lsf` (empty set if remote dir does not yet exist), fetches each `*.txt` via `rclone.cat`, unions non-empty keys, persists `index-cache.txt` via `fs.write` only when `persist` is `True`, and returns the set.
    - `install_rclone(exec_, *, env, cwd, python_executable=sys.executable, finder=None, which=shutil.which) -> str`: runs `["uv", "pip", "install", "--python", python_executable, "rclone-bin"]` via `exec_.run`, resolves the installed binary via `resolve_rclone_binary(finder=finder, which=which)`, and runs `[binary, "version"]` directly via `exec_.run` (without `--config`, raising `RcloneError` on non-zero exit), returning the trimmed version output.
    - `setup_backup(rclone, *, remote_spec, client_id, client_secret, fs, chmod=os.chmod) -> dict`: validates `remote_spec` and non-blank credentials, writes drive config via `upsert_drive_config`, runs `await rclone.reconnect(remote_name)`, calls `await rclone.mkdir(remote_spec)` and `await rclone.lsd(remote_spec)`, and returns `{remote, config_path, verified: True}`.
    - `probe_backup(rclone, *, remote_spec, exists=Path.exists) -> dict`: verifies `rclone.version()`, verifies `exists(rclone.config_path)` (else raises `BackupError` directing to `clutch backup setup`), verifies `mkdir` + `lsd` on `remote_spec`, returns `{version, config_path, remote, ok: True}`.
    - `run_backup(*, store, git, repo, redactor, config, rclone, fs, data_dir, clock, evidence=False, dry_run=False, kinds=("implement", "preference", "review", "diagnosis", "ticket", "conflict", "triage"), box_messages=(), index=None, staging_dir=None, db_lookup=lookup_db_project) -> dict`:
      - Resolves `project_id`, `clone_dir`, `clone_id` via `load_or_create_clone_id(clone_dir, fs, persist=not dry_run)`, and remote paths under `<remote_spec>/<project_id>/`.
      - Calls `training.render(...)` to build scrubbed training records across all requested `kinds`.
      - Loads `known_keys` via `load_known_keys(clone_dir, remote_index_dir, rclone, fs, persist=not dry_run)`, filters out already-uploaded keys (and in-run duplicates), counts `new_records` and `skipped_records`.
      - If `new_records > 0` and `not dry_run`: writes `<batch>.jsonl` and `<batch>.txt` in `staging_dir` (default `clone_dir / "staging"`), uploads batch to `clones/<clone-id>/records/<batch>.jsonl` FIRST with `copyto(..., immutable=True, ignore_existing=True)`, THEN uploads index to `clones/<clone-id>/index/<batch>.txt` with `copyto(..., immutable=True, ignore_existing=True)`, updates `clone_dir / "index-cache.txt"`, and removes the staging files.
      - If `evidence`: walks `store.root / "blobs"` (`<prefix>/<sha256>`) and uploads each blob to `<base>/evidence/blobs/<sha256>` with `immutable=False, ignore_existing=True` (unless `dry_run`); walks `store.root / "calls"` (`<entry>/{start.json,end.json,normalized/*.json}`) and uploads each file to `<base>/evidence/clones/<clone-id>/calls/<rel>` with `immutable=True, ignore_existing=True` (unless `dry_run`), counting and skipping immutable conflicts rather than overwriting.
      - Writes `clone_dir / "last-backup.json"` when `not dry_run`, and returns summary dict (`project_id`, `clone_id`, `remote_path`, `dry_run`, `new_records`, `skipped_records`, `blobs_uploaded`, `calls_uploaded`, `skipped_calls`, `bytes_uploaded`).
- `clutch/__main__.py`:
  - Import `Backup` from `clutch.config`, `BackupError` from `clutch.backup`, `RcloneError` from `clutch.rclone`, and `default_data_dir` from `clutch.statedb`.
  - Add top-level `backup` group in `_parser()` with `_command`-registered subcommands `install`, `setup` (`--remote`, `--rclone-config`), `probe` (`--remote`, `--rclone-config`), and `run` (`--evidence`, `--dry-run`, `--data-dir PATH`), each with complete `summary`, `does`, `reads`, `writes`, `lock`, `exits`, and parseable `examples`.
  - Update the pre-`load_config` exemption condition in `main(...)` to include `(args.verb == "backup" and args.backup_verb in {"install", "setup", "probe"})` so those three subcommands execute without requiring `config.yaml`, and add `"backup": handle_backup` to `handlers`.
  - Add `handle_backup()` in `main(...)`:
    - For `backup install`: runs `backup.install_rclone(exec_=exec_ or SubprocessExec(), env=env, cwd=repo)` and prints the rclone version.
    - For `backup setup` and `backup probe`: reads `Backup()` defaults, or loads `load_config(args.config, cwd=repo).backup` when `(args.config or repo / "config.yaml").is_file()` (so a present but invalid config still fails closed). `setup` prompts interactively for client ID and client secret via `terminal` / `getpass`, refusing non-interactive stdin unless `terminal` is injected, and never accepts client secret as a CLI flag.
    - For `backup run`: runs after `load_config` with `checkout`; enforces `config.training_data.require_enabled()`; sets `data_dir = args.data_dir if args.data_dir is not None else default_data_dir(env)` and ALWAYS builds `EvidenceStore(data_dir, checkout.fs, checkout.fs.read_bytes, checkout.fs.size, redactor.scrub)` with zero silent fallback to `config.state_dir`; loads `file_index = training.index_files(index.index_dir(repo, env=env), checkout.fs.size)` and `box_messages = Box(config.state_dir / BOX_DIR, checkout.fs).messages()` (matching `handle_training()`); calls `backup.run_backup(...)` with all 7 default kinds, prints counts and remote path, and returns 0.
  - Handle `BackupError` (printing `clutch backup: {exc.message} -- {exc.paved_road}`) and `RcloneError` (printing `clutch backup: {exc} -- check rclone installation and remote configuration, then retry clutch backup`) in `main(...)`'s refusal handler returning exit 2.
  - Nothing else changes in `clutch/__main__.py`.
- Documentation updates (Check owns `clutch:meta` header refresh automatically; none of the Verification tests check `clutch:meta` hashes):
  - `clutch/docs/host-running.md`: add `backup install`, `backup setup`, `backup probe`, and `backup run` rows to the verb table (matching `_parser()` for `tests/unit/test_host_running.py::test_verb_table_matches_parser`, with zero `dev.py` mentions).
  - `clutch/docs/host-contract.md`: in the `config-fields` YAML block, add `backup: {remote: gdrive:clutch-training, project: null, rclone_config: null}` under `Config.defaults` (matching `index: {embed: null, implement_hint: false}` because `tests/integration/test_host_contract.py::inventory` compares `BaseModel.model_dump()` directly against the nested dict) and add a `Backup:` block (`required: []`, `defaults: {remote: gdrive:clutch-training, project: unset, rclone_config: unset}`, matching `Index:` where `inventory()` maps top-level `"unset"` to `None`).
  - `clutch/docs/host-training.md`: add a `## Google Drive backup` section covering `clutch backup install|setup|probe|run`, `--evidence`, `--dry-run`, `--data-dir`, Drive folder layout, `drive.file` scope (changing OAuth clients re-uploads), and secret/redaction handling (zero `dev.py` mentions).
  - `docs/how-clutch-works.md`: add `backup install`, `backup setup`, `backup probe`, and `backup run` rows to section `2.1 Verbs`.
  - `README.md`: add `uv run clutch backup install|setup|probe|run` entries above `## Developing clutch` (using only `uv run clutch backup ...` so `tests/unit/test_readme.py` passes).
- Create `tests/unit/test_backup.py` (unit tests using `tmp_path` and in-memory fakes only; zero real subprocesses, network calls, or repo file reads):
  - Use `tests/git_fake.py::GitFake` for any git seam double in `run_backup` and CLI tests (never define a local Git stand-in class or `FakeGit`/`fake_git` identifier that violates `tests/integration/test_git_fake_adoption.py`), while keeping `Git.remote_url`'s real argv test driving `clutch.git.Git` with `FakeExec`.
  - `Backup` config defaults, explicit values, `rclone_config` resolution, refusal of blank/unknown keys, and named test `test_backup_config_refuses_nested_null` loading `backup: {project: null}` and `backup: {rclone_config: null}` via `load_config_text` and asserting `ConfigError` with `.key == "backup.project"` / `"backup.rclone_config"`.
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
    - `--dry-run` performs zero `copyto` calls and writes no `clone-id`, `index-cache.txt`, or `last-backup.json` (even starting from a missing local cache).
    - `--evidence` uploads blobs to `evidence/blobs/<sha256>` with `--ignore-existing` (no `--immutable`) and calls to `evidence/clones/<clone-id>/calls/...` with `--immutable --ignore-existing`, counting and skipping immutable conflicts rather than failing or overwriting.
  - CLI parsing and dispatch in `clutch/__main__.py`:
    - Named test `test_cli_backup_no_config_verbs` verifying `backup install`, `backup setup`, and `backup probe` succeed in an empty `tmp_path` with no `config.yaml` (and refuse when `config.yaml` is invalid or rclone/remote fails with exit 2).
    - Named test `test_cli_backup_run_uses_data_dir_without_fallback` verifying `clutch backup run` uses `--data-dir` (or `default_data_dir(env)` when omitted) for `EvidenceStore`, never silently falls back to `config.state_dir`, and passes `index` and `box_messages` through to `run_backup`.
- Create `tests/integration/test_backup_packaging.py` (read-only repo-file checks anchored on `Path(__file__).resolve().parents[2]`, zero disk writes or subprocesses):
  - Asserts `pyproject.toml` declares `backup = ["rclone-bin"]` under `[project.optional-dependencies]`.
  - Asserts `uv.lock` (parsed via `tomllib` from `Path(__file__).resolve().parents[2] / "uv.lock"`) lists `rclone-bin` under the `clutchwork` package's `optional-dependencies.backup`.
  - Asserts `clutch/docs/host-contract.md` `config-fields` YAML block satisfies `inventory(Config, rows["Config"])` and `inventory(Backup, rows["Backup"])` with `Backup` present in `rows`.
  - Asserts `clutch/docs/host-training.md` includes `## Google Drive backup` documenting `clutch backup` verbs and `drive.file`.

Out:
- Restore / merge verb (`clutch backup pull`) — explicitly out of scope in `docs/training-backup-plan.md` ("Not in scope").
- Scheduled/automatic backups — explicitly out of scope in `docs/training-backup-plan.md`.
- `host doctor` backup row and `view status` last-backup line — not requested by `docs/roadmap.md` row 252 (`clutch backup install|setup|probe|run`); untouched so existing `test_doctor_overdue.py` and `test_doctor.py` exact-output assertions remain unchanged.
- `clutch/index.py`, `clutch/fold.py`, `clutch/training.py`, `clutch/evidence/store.py`, `clutch/help.py`, and any hot test files (`tests/integration/test_cli.py`, etc.).

## Scope fence
- pyproject.toml
- uv.lock
- clutch/config.py
- clutch/git.py
- tests/git_fake.py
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
1. `pyproject.toml` declares `backup = ["rclone-bin"]` under `[project.optional-dependencies]` (not omitted or misspelled) and `uv.lock` is regenerated and committed in sync with `pyproject.toml` so unfrozen `uv run` leaves a clean worktree, verified by `./dev.py test tests/integration/test_backup_packaging.py`.
2. `clutch/config.py` defines `Backup` with defaults `remote="gdrive:clutch-training"`, `project=None`, `rclone_config=None`, refuses blank/nested-null/unknown keys via `_find_null` and strict validation (not silently accepting them), and `clutch/docs/host-contract.md` `config-fields` matches `Config` and `Backup` under `inventory()`, verified by `./dev.py test tests/unit/test_backup.py tests/integration/test_backup_packaging.py`.
3. `clutch/rclone.py` runs `rclone` strictly via argv lists through `ProcessExec` (never `shell=True`), resolves `rclone_bin` before `PATH`, raises `RcloneNotFound` with a paved road naming `clutch backup install` when absent (not a raw `FileNotFoundError`), and passes `--immutable` and `--ignore-existing` on `copyto`, verified by `./dev.py test tests/unit/test_backup.py`.
4. `clutch/backup.py` partitions backups by `project_id` and per-clone `clone_id` so two clones of the same repo never share a `clones/<clone-id>/` remote path, computes `record_key` without the record body so repeated runs or extra body fields upload zero duplicates, rebuilds a missing local index cache from remote `index/*.txt`, uploads each batch `.jsonl` strictly before its index `.txt`, performs zero uploads or state writes on `--dry-run`, uploads `--evidence` blobs with `--ignore-existing` and per-clone call records with `--immutable --ignore-existing` (skipping immutable conflicts instead of overwriting), and writes `client_secret` only to the rclone config file (never on argv), verified by `./dev.py test tests/unit/test_backup.py`.
5. `clutch backup install|setup|probe|run` parse, print complete help and parseable examples, allow `install|setup|probe` without `config.yaml`, wire `backup run` to `--data-dir` (defaulting to `default_data_dir(env)` without silent fallback) plus `index` and `box_messages`, exit 0 on success and exit 2 with `clutch backup: ... -- ...` on refusal, and keep `clutch/` free of `dev.py` references, verified by `./dev.py test tests/unit/test_backup.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_backup_packaging.py`.
6. `tests/git_fake.py::GitFake` defines `remote_url(self, dir: Path, name: str = "origin") -> str | None` with `@_method(None)` matching `clutch/git.py::Git.remote_url`, and `tests/unit/test_backup.py` uses `GitFake` for all git seam doubles (no local Git stand-in class), verified by `./dev.py test tests/unit/test_git_fake.py tests/integration/test_git_fake_adoption.py tests/unit/test_backup.py`.

## Verification
```
./dev.py test tests/unit/test_backup.py tests/unit/test_git_fake.py tests/integration/test_git_fake_adoption.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_backup_packaging.py
```

## Definition of rejected
- Any `shell=True` or shell-assembled command in `clutch/rclone.py` or `clutch/backup.py`.
- Passing OAuth `client_secret` or token on any command-line argv, or writing rclone credentials into the repository checkout.
- Uploading an index file before its matching batch file, or using an rclone verb/flag that deletes, renames, or overwrites remote files.
- Any mention of `dev.py` under `clutch/` or any failing test in `test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_help.py`, or `test_backup_packaging.py`.
- Editing any file outside `## Scope fence` or adding tests to a hot test file.

## Time budget
- expected: 15m
- stuck: 30m
