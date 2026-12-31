"""Append scrubbed training batches and optional raw evidence to Drive."""

import configparser
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sys
from collections.abc import Mapping
from datetime import UTC
from pathlib import Path
from typing import Any

import duckdb

from clutch import training
from clutch.rclone import DirectoryMissing, Rclone, RcloneError, resolve_rclone_binary
from clutch.seams import ExecutableNotFound, FileSystem


class BackupError(Exception):
    def __init__(self, message, paved_road):
        super().__init__(message)
        self.message, self.paved_road = message, paved_road


def default_rclone_config(env=None, home=None) -> Path:
    root = (os.environ if env is None else env).get("XDG_CONFIG_HOME")
    return (Path(root) if root else Path(home or Path.home()) / ".config") / "clutch/rclone.conf"


def parse_remote_spec(remote_spec: str) -> tuple[str, str]:
    name, sep, root = remote_spec.partition(":")
    if not sep or not re.fullmatch(r"[\w.][\w.-]*", name) or any(c in root for c in "\r\n\0"):
        raise BackupError("invalid backup remote", "use a remote such as gdrive:clutch-training")
    return name, root


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def resolve_project_id(repo: Path, *, origin_url: str | None = None, override: str | None = None, db_project_id: str | None = None, db_slug: str | None = None) -> str:
    project = override
    if project is None:
        project = repo.name
        if origin_url and origin_url.strip():
            project += f"-{_digest(origin_url.strip())[:8]}"
        elif db_project_id:
            project = f"{db_slug or repo.name}-{db_project_id[:8]}"
    if project.strip() in ("", ".", "..") or "/" in project or "\\" in project:
        raise BackupError("invalid project name", "set backup.project to one directory name")
    return project


def lookup_db_project(data_dir: Path, repo: Path, *, connect=duckdb.connect) -> tuple[str | None, str | None]:
    try:
        with connect(str(data_dir / "state.duckdb"), read_only=True) as db:
            return db.execute("SELECT id, slug FROM projects WHERE root_path = ?", [str(repo.resolve())]).fetchone() or (None, None)
    except OSError, duckdb.Error:
        return None, None


def clone_state_dir(data_dir: Path, project_id: str, repo: Path) -> Path:
    return data_dir / "backup" / project_id / "clones" / _digest(str(repo.resolve()))[:12]


def _read(path, fs):
    try:
        return fs.read_bytes(path).decode()
    except FileNotFoundError:
        return None


def load_or_create_clone_id(clone_dir: Path, fs: FileSystem, *, generate=lambda: secrets.token_hex(8), persist: bool = True) -> str:
    path = clone_dir / "clone-id"
    if existing := (_read(path, fs) or "").strip():
        return existing
    identity = generate()
    if persist:
        fs.write(path, identity.encode())
    return identity


def record_key(clone_id: str, record: Mapping[str, Any]) -> str:
    return _digest(json.dumps([clone_id, record["kind"], sorted(record["call_keys"]), record["label"]], separators=(",", ":"), ensure_ascii=True))


def upsert_drive_config(config_path: Path, remote_name: str, client_id: str, client_secret: str, fs: FileSystem, *, chmod=os.chmod) -> None:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(_read(config_path, fs) or "")
        parser[remote_name] = dict(type="drive", scope="drive.file", client_id=client_id, client_secret=client_secret)
        output = io.StringIO()
        parser.write(output)
    except configparser.Error:
        raise BackupError("invalid rclone config", "select a separate file with --rclone-config") from None
    fs.write(config_path, output.getvalue().encode())
    if chmod is not None and config_path.exists():
        chmod(config_path, 0o600)


def _keys(keys):
    return "".join(key + "\n" for key in sorted(keys)).encode()


async def _listing(rclone, path):
    try:
        return await rclone.lsf(path)
    except DirectoryMissing:
        return []


async def load_known_keys(clone_dir: Path, remote_index_dir: str, rclone: Rclone, fs: FileSystem, *, persist: bool = True) -> set[str]:
    cache = clone_dir / "index-cache.txt"
    if (text := _read(cache, fs)) is not None:
        return set(text.split())
    known = set()
    for name in await _listing(rclone, remote_index_dir):
        if name.endswith(".txt"):
            known.update((await rclone.cat(f"{remote_index_dir}/{name}")).decode().split())
    if persist:
        fs.write(cache, _keys(known))
    return known


async def install_rclone(exec_, *, env, cwd, python_executable=sys.executable, finder=None, which=shutil.which) -> str:
    try:
        rc, _, _ = await exec_.run(["uv", "pip", "install", "--python", python_executable, "rclone-bin"], cwd=cwd, env=env, timeout=300)
        if rc:
            raise RcloneError(f"uv install failed (exit {rc})")
        binary = resolve_rclone_binary(finder=finder, which=which)
        rc, out, _ = await exec_.run([binary, "version"], cwd=cwd, env=env, timeout=300)
    except ExecutableNotFound as exc:
        raise RcloneError(str(exc)) from None
    if rc:
        raise RcloneError(f"rclone version failed (exit {rc})")
    return out.strip()


async def setup_backup(rclone, *, remote_spec, client_id, client_secret, fs, chmod=os.chmod) -> dict:
    name, _ = parse_remote_spec(remote_spec)
    if any(not v.strip() or len(v.splitlines()) != 1 for v in (client_id, client_secret)):
        raise BackupError("invalid OAuth credentials", "enter a client ID and secret at clutch backup setup")
    upsert_drive_config(rclone.config_path, name, client_id, client_secret, fs, chmod=chmod)
    await rclone.reconnect(name)
    await rclone.mkdir(remote_spec)
    await rclone.lsd(remote_spec)
    return dict(remote=remote_spec, config_path=str(rclone.config_path), verified=True)


async def probe_backup(rclone, *, remote_spec, exists=Path.exists) -> dict:
    parse_remote_spec(remote_spec)
    version = await rclone.version()
    if not exists(rclone.config_path):
        raise BackupError("missing rclone config", "run clutch backup setup")
    await rclone.mkdir(remote_spec)
    await rclone.lsd(remote_spec)
    return dict(version=version, config_path=str(rclone.config_path), remote=remote_spec, ok=True)


def _evidence_files(root, fs, clone_id):
    blobs = root / "blobs"
    for prefix in fs.entries(blobs):
        if re.fullmatch("[0-9a-f]{2}", prefix):
            for name in fs.entries(blobs / prefix):
                if name.startswith(prefix) and re.fullmatch("[0-9a-f]{64}", name):
                    yield blobs / prefix / name, "blobs", False
    calls = root / "calls"
    for entry in fs.entries(calls):
        directory = calls / entry
        dest = f"clones/{clone_id}/calls/{entry}"
        for name in fs.entries(directory):
            if name in ("start.json", "end.json"):
                yield directory / name, dest, True
            elif name == "normalized":
                for view in fs.entries(directory / name):
                    if view.endswith(".json"):
                        yield directory / name / view, dest + "/normalized", True


async def run_backup(
    *,
    store,
    git,
    repo,
    redactor,
    config,
    rclone,
    fs,
    data_dir,
    clock,
    evidence=False,
    dry_run=False,
    kinds=("implement", "preference", "review", "diagnosis", "ticket", "conflict", "triage"),
    box_messages=(),
    index=None,
    staging_dir=None,
    db_lookup=lookup_db_project,
) -> dict:
    remote = config.backup.remote
    parse_remote_spec(remote)
    override = config.backup.project
    origin = None if override else await git.remote_url(repo)
    identity, slug = db_lookup(data_dir, repo) if not (origin or override) else (None, None)
    project = resolve_project_id(repo, origin_url=origin, override=override, db_project_id=identity, db_slug=slug)
    directory = clone_state_dir(data_dir, project, repo)
    clone = load_or_create_clone_id(directory, fs, persist=not dry_run)
    base = f"{remote.rstrip('/')}/{project}"
    dest = f"{base}/clones/{clone}"
    states = training.ticket_states(data_dir / "state.duckdb", fs.size, repo) if "triage" in kinds else {}
    files, _ = await training.render(store, git, repo, redactor, config.training_data, fs.read_bytes, kinds=kinds, index=index, box_messages=box_messages, ticket_states=states)
    known = await load_known_keys(directory, dest + "/index", rclone, fs, persist=not dry_run)
    fresh = {}
    skipped = 0
    for data in files.values():
        for line in data.splitlines():
            key = record_key(clone, json.loads(line))
            if key in known or key in fresh:
                skipped += 1
            else:
                fresh[key] = line
    summary = dict(
        project_id=project, clone_id=clone, remote_path=base, dry_run=dry_run, new_records=len(fresh), skipped_records=skipped, blobs_uploaded=0, calls_uploaded=0, skipped_calls=0, bytes_uploaded=0
    )
    if dry_run:
        return summary
    if fresh:
        staging = staging_dir or directory / "staging"
        batch = clock().astimezone(UTC).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(8)
        # Interrupted publication must rebuild from Drive, even if the index
        # reached Drive just before the process stopped.
        fs.remove(directory / "index-cache.txt")
        for folder, ext, data in (("records", "jsonl", b"\n".join(fresh.values()) + b"\n"), ("index", "txt", _keys(fresh))):
            path = staging / f"{batch}.{ext}"
            fs.write(path, data)
            try:
                await rclone.copyto(path, f"{dest}/{folder}/{path.name}", immutable=True, ignore_existing=True)
                summary["bytes_uploaded"] += len(data)
            finally:
                fs.remove(path)
        fs.write(directory / "index-cache.txt", _keys(known.union(fresh)))
    if evidence:
        listings = {}
        for path, folder, call in _evidence_files(store.root, fs, clone):
            target = f"{base}/evidence/{folder}"
            if target not in listings:
                listings[target] = set(await _listing(rclone, target))
            if path.name in listings[target]:
                summary["skipped_calls"] += int(call)
                continue
            try:
                await rclone.copyto(path, f"{target}/{path.name}", immutable=call, ignore_existing=True)
            except RcloneError as exc:
                if not call or "immutable" not in str(exc).lower():
                    raise
                summary["skipped_calls"] += 1
                continue
            summary["calls_uploaded" if call else "blobs_uploaded"] += 1
            summary["bytes_uploaded"] += fs.size(path)
    fs.write(directory / "last-backup.json", json.dumps(summary).encode())
    return summary
