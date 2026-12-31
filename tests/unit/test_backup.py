"""Backup contracts with a simulated remote and process boundary."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for backup config, the rclone wrapper, project/clone id resolution, setup/probe/install, batched record and evidence uploads to a simulated Drive remote, and the clutch backup CLI verbs.
# relates: [clutch/__main__.py, clutch/backup.py, clutch/config.py, clutch/evidence/store.py, clutch/git.py, clutch/index.py, clutch/rclone.py, clutch/seams.py]
# owner: engine
# verified: 690cd7b0
# hash: a0b806c483f3df4c2db17d39e08611feb5fcf52029f01b9dc5213e99205eea3a

import hashlib
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import backup as b
from clutch import index, training
from clutch import rclone as r
from clutch.__main__ import main
from clutch.config import Backup, ConfigError, load_config_text
from clutch.evidence.store import EvidenceStore
from clutch.git import Git
from clutch.seams import ExecutableNotFound, LocalFileSystem
from tests.config_fixture import build_config
from tests.fakes import FakeClock, FakeExec, FakeFileSystem
from tests.git_fake import GitFake


def config(root, extra=""):
    return load_config_text(build_config() + extra, path=root / "config.yaml", cwd=root)


def test_backup_config(tmp_path):
    assert config(tmp_path).backup.model_dump() == dict(remote="gdrive:clutch-training", project=None, rclone_config=None)
    assert config(tmp_path, "backup: {remote: 'team:foo', project: demo, rclone_config: ../drive}").backup == Backup(remote="team:foo", project="demo", rclone_config=tmp_path / "../drive")


@pytest.mark.parametrize("field", ["project", "rclone_config"])
def test_backup_config_refuses_nested_null(tmp_path, field):
    with pytest.raises(ConfigError) as caught:
        config(tmp_path, f"backup: {{{field}: null}}")
    assert caught.value.key == "backup." + field


@pytest.mark.parametrize("bad", ["null", "{remote: ' '}", "{project: ' '}", "{rclone_config: ' '}", "{other: x}"])
def test_invalid_backup(tmp_path, bad):
    with pytest.raises(ConfigError):
        config(tmp_path, "backup: " + bad)


@pytest.mark.asyncio
async def test_remote_url(tmp_path):
    process = FakeExec()
    git = Git(process, env={}, timeout=1)
    results = []
    for rc, out in [(0, " url\n"), (0, "  "), (1, "stale")]:
        process.result = (rc, out, "")
        results.append(await git.remote_url(tmp_path))
    assert (process.calls, results) == ([["git", "-C", str(tmp_path), "remote", "get-url", "origin"]] * 3, ["url", None, None])


def test_binary():
    assert r.resolve_rclone_binary(finder=lambda: "pkg", which=lambda _: "other") == "pkg"
    assert r.resolve_rclone_binary(finder=lambda: None, which=lambda name: "bin/" + name) == "bin/rclone"
    with pytest.raises(r.RcloneNotFound, match="clutch backup install"):
        r.resolve_rclone_binary(finder=lambda: None, which=lambda _: None)


@pytest.mark.asyncio
async def test_wrapper(tmp_path):
    proc = FakeExec((0, "text\n", ""))
    client = r.Rclone(proc, config_path=tmp_path / "private", binary="tool", env={}, cwd=tmp_path)
    await client.copyto(tmp_path, "a:path")
    await client.copyto(tmp_path, "a:blob", immutable=False)
    listing = await client.lsf("a:dir")
    data = await client.cat("a:key")
    prefix = ["tool", "--config", str(tmp_path / "private")]
    assert (listing, data, proc.calls) == (
        ["text"],
        b"text\n",
        [
            [*prefix, "copyto", str(tmp_path), "a:path", "--immutable", "--ignore-existing"],
            [*prefix, "copyto", str(tmp_path), "a:blob", "--ignore-existing"],
            [*prefix, "lsf", "a:dir", "--files-only"],
            [*prefix, "cat", "a:key"],
        ],
    )
    proc.result = (1, "secret", "secret")
    with pytest.raises(r.RcloneError, match="^rclone lsd failed .exit 1.$"):
        await client.lsd("a:dir")
    proc.result = (3, "", "missing")
    with pytest.raises(r.DirectoryMissing):
        await client.lsf("a:dir")
    proc.result = (1, "", "immutable file modified")
    with pytest.raises(r.RcloneError, match="^immutable conflict$"):
        await client.copyto(tmp_path, "a:dir/file")
    proc.result = (0, "", "")
    with pytest.raises(r.RcloneError, match="overwrite protection"):
        await client.copyto(tmp_path, "a:path", immutable=False, ignore_existing=False)
    proc.run = AsyncMock(side_effect=ExecutableNotFound("tool"))
    with pytest.raises(r.RcloneNotFound, match="clutch backup install"):
        await client.version()


def test_projects(tmp_path):
    repo = tmp_path / "one" / "demo"
    db = dict(db_project_id="1234567890", db_slug="registered")
    assert [b.resolve_project_id(repo, **opts) for opts in [dict(**db, origin_url=" git ", override="specific"), dict(**db, origin_url=" git "), db, {}]] == [
        "specific",
        "demo-" + hashlib.sha256(b"git").hexdigest()[:8],
        "registered-12345678",
        "demo",
    ]
    assert b.clone_state_dir(tmp_path, "same", repo) != b.clone_state_dir(tmp_path, "same", tmp_path / "two" / "demo")


@pytest.mark.parametrize("bad", [" ", "..", "a/b", "a\\b"])
def test_bad_project(tmp_path, bad):
    with pytest.raises(b.BackupError):
        b.resolve_project_id(tmp_path, override=bad)


def test_project_lookup(tmp_path):
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = ("abc", "slug")

    connect = Mock(return_value=nullcontext(connection))
    assert b.lookup_db_project(tmp_path, tmp_path, connect=connect) == ("abc", "slug")
    connect.assert_called_once_with(str(tmp_path / "state.duckdb"), read_only=True)
    assert b.lookup_db_project(tmp_path, tmp_path, connect=Mock(side_effect=OSError)) == (None, None)


RECORD = dict(kind="review", call_keys=["z", "a"], label="negative")


def test_key():
    key = b.record_key("one", RECORD)
    assert key == b.record_key("one", dict(RECORD, call_keys=["a", "z"], extra=42))
    assert key != b.record_key("two", RECORD)


@pytest.mark.parametrize("bad", ["drive", ":folder", "my drive:folder"])
def test_bad_remote(bad):
    with pytest.raises(b.BackupError):
        b.parse_remote_spec(bad)


@pytest.mark.asyncio
async def test_setup_probe(tmp_path):
    process = FakeExec((0, "v1\n", ""))
    path = tmp_path / "drive"
    client = r.Rclone(process, config_path=path, env={}, binary="bin", cwd=tmp_path)
    with pytest.raises(b.BackupError, match="missing"):
        await b.probe_backup(client, remote_spec="d:root")
    with pytest.raises(b.BackupError, match="credentials"):
        await b.setup_backup(client, remote_spec="d:root", client_id=" ", client_secret="secret", fs=LocalFileSystem())
    path.write_text("[other]\ntype = local\n")
    path.chmod(0o644)
    setup = await b.setup_backup(client, remote_spec="d:root", client_id="id", client_secret="secret", fs=LocalFileSystem())
    probe = await b.probe_backup(client, remote_spec="d:root")
    prefix = ["bin", "--config", str(path)]
    checks = [[*prefix, "mkdir", "d:root"], [*prefix, "lsd", "d:root"]]
    assert (setup, probe, process.calls) == (
        dict(remote="d:root", config_path=str(path), verified=True),
        dict(remote="d:root", config_path=str(path), version="v1", ok=True),
        [["bin", "version"], [*prefix, "config", "reconnect", "d:", "--auto-confirm"], *checks, ["bin", "version"], *checks],
    )
    assert (path.stat().st_mode & 0o777, path.read_text().splitlines()) == (
        0o600,
        ["[other]", "type = local", "", "[d]", "type = drive", "scope = drive.file", "client_id = id", "client_secret = secret", ""],
    )
    process.result = (1, "", "unreachable")
    with pytest.raises(r.RcloneError):
        await b.setup_backup(client, remote_spec="d:root", client_id="id", client_secret="secret", fs=LocalFileSystem())


@pytest.mark.asyncio
async def test_install(tmp_path):
    proc = FakeExec((0, "version\n", ""))
    kwargs = dict(env={}, cwd=tmp_path, finder=lambda: "bin", python_executable="py")
    assert (await b.install_rclone(proc, **kwargs), proc.calls) == ("version", [["uv", "pip", "install", "--python", "py", "rclone-bin"], ["bin", "version"]])
    proc.result = (1, "", "")
    with pytest.raises(r.RcloneError, match="uv"):
        await b.install_rclone(proc, **kwargs)
    proc.run = AsyncMock(side_effect=[(0, "", ""), (1, "", "")])
    with pytest.raises(r.RcloneError, match="version"):
        await b.install_rclone(proc, **kwargs)


class Drive:
    def __init__(self, fs):
        self.fs = fs
        self.files = {}
        self.copies = []
        self.reads = []

    async def lsf(self, path):
        found = [key.rsplit("/", 1)[1] for key in self.files if key.rsplit("/", 1)[0] == path]
        if not found:
            raise r.DirectoryMissing()
        return found

    async def cat(self, path):
        self.reads.append(path)
        return self.files[path]

    async def copyto(self, path, target, *, immutable, ignore_existing):
        self.copies.append((target, immutable, ignore_existing))
        if target.endswith("end.json"):
            raise r.RcloneError("immutable conflict")
        self.files[target] = self.fs.read_bytes(path)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    ids = iter(range(1, 20))
    monkeypatch.setattr(b.secrets, "token_hex", lambda size: f"{next(ids):0{2 * size}x}")
    fs = FakeFileSystem()
    remote = Drive(fs)
    store = EvidenceStore(tmp_path, fs, fs.read_bytes, fs.size, str)
    record = RECORD.copy()

    async def render(*args, **kwargs):
        return {"review.jsonl": (json.dumps(record) + "\n").encode() * 2}, {}

    monkeypatch.setattr(training, "render", render)

    async def run(folder="one", **opts):
        return await b.run_backup(
            store=store, git=GitFake(remote_url="url"), repo=tmp_path / folder / "demo", redactor=None, config=config(tmp_path), rclone=remote, fs=fs, data_dir=tmp_path, clock=FakeClock(), **opts
        )

    return SimpleNamespace(run=run, fs=fs, remote=remote, record=record, store=store)


@pytest.mark.asyncio
async def test_batches(rig, tmp_path):
    result = await rig.run()
    clone = result["clone_id"]
    project = "demo-" + hashlib.sha256(b"url").hexdigest()[:8]
    base = f"gdrive:clutch-training/{project}/clones/{clone}"
    batch = Path(rig.remote.copies[0][0]).stem
    records = f"{base}/records/{batch}.jsonl"
    index = f"{base}/index/{batch}.txt"
    assert rig.remote.copies == [(records, True, True), (index, True, True)]
    directory = b.clone_state_dir(tmp_path, project, tmp_path / "one/demo")
    cache = directory / "index-cache.txt"
    key = (b.record_key(clone, RECORD) + "\n").encode()
    assert (rig.fs.files[cache], json.loads(rig.fs.files[directory / "last-backup.json"]), rig.remote.files) == (key, result, {records: (json.dumps(RECORD) + "\n").encode(), index: key})
    rig.remote.copies.clear()
    rig.record["extra"] = "new field"
    again = await rig.run()
    assert (again["skipped_records"], rig.remote.copies, rig.remote.reads) == (2, [], [])
    rig.fs.remove(cache)
    rebuilt = await rig.run()
    assert (rebuilt["skipped_records"], rig.remote.reads, rig.remote.copies, rig.fs.files[cache]) == (2, [index], [], key)


@pytest.mark.asyncio
async def test_clones(rig):
    first = await rig.run()
    second = await rig.run("two")
    assert first["clone_id"] != second["clone_id"]
    assert [target.split("/clones/")[1].split("/")[0] for target, _, _ in rig.remote.copies] == [first["clone_id"]] * 2 + [second["clone_id"]] * 2


@pytest.mark.asyncio
async def test_evidence_and_preview(rig):
    digest = "ab" * 32
    root = rig.store.root
    rig.fs.write(root / "blobs" / "ab" / digest, b"blob")
    for name in ["start.json", "end.json", "normalized/view.json"]:
        rig.fs.write(root / "calls" / "sample" / name, b"call")
    before = rig.fs.files.copy()
    preview = await rig.run(dry_run=True, evidence=True)
    assert (preview["new_records"], rig.fs.files, rig.remote.copies) == (1, before, [])
    result = await rig.run(evidence=True)
    base = result["remote_path"] + "/evidence"
    calls = f"{base}/clones/{result['clone_id']}/calls/sample"
    assert (result["blobs_uploaded"], result["calls_uploaded"], result["skipped_calls"], rig.remote.copies[2:]) == (
        1,
        2,
        1,
        [(f"{base}/blobs/{digest}", False, True), *[(calls + "/" + name, True, True) for name in ["end.json", "normalized/view.json", "start.json"]]],
    )


def test_cli_backup_no_config_verbs(tmp_path, monkeypatch):
    repo = tmp_path / "checkout"
    repo.mkdir()
    monkeypatch.setitem(sys.modules, "rclone_bin", SimpleNamespace(get_rclone_path=lambda: "bin"))
    proc = FakeExec((0, "v1", ""))

    def invoke(action):
        return main(["backup", action], cwd=repo, env={"XDG_CONFIG_HOME": str(tmp_path)}, exec_=proc, terminal=(lambda: True, lambda _: "value"))

    assert [invoke(v) for v in ("install", "setup", "probe")] == [0, 0, 0]
    assert main(["backup", "setup", "--rclone-config", "local.conf"], cwd=repo, env={}, exec_=proc, terminal=(lambda: True, lambda _: "value")) == 2
    proc.result = (1, "", "denied")
    assert [invoke(v) for v in ("install", "setup", "probe")] == [2, 2, 2]
    proc.result = (0, "v1", "")
    (repo / "config.yaml").write_text("bad")
    assert [invoke(v) for v in ("setup", "probe")] == [2, 2]


@pytest.mark.parametrize("explicit", [False, True])
def test_cli_backup_run_uses_data_dir_without_fallback(tmp_path, monkeypatch, explicit):
    repo = tmp_path / "checkout"
    repo.mkdir()
    (repo / "config.yaml").write_text(build_config() + "training_data: {enabled: true}\n")
    monkeypatch.setattr(r, "resolve_rclone_binary", lambda: "bin")
    monkeypatch.setattr("clutch.__main__.Git", lambda *a, **kw: GitFake())
    run = AsyncMock(return_value={"new_records": 3})
    monkeypatch.setattr(b, "run_backup", run)
    monkeypatch.setattr(training, "index_files", lambda path, size: {str(path): "index"})
    monkeypatch.setattr("clutch.__main__.Box.messages", lambda self: ["message"])
    args = ["--data-dir", str(tmp_path / "custom")] if explicit else []
    env = {"XDG_DATA_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    assert main(["backup", "run", "--dry-run", "--evidence", *args], cwd=repo, env=env, exec_=FakeExec()) == 0
    kw = run.await_args.kwargs
    expected = tmp_path / ("custom" if explicit else "clutch")
    assert (kw["store"].root, kw["data_dir"], kw["index"], kw["box_messages"], kw["dry_run"], kw["evidence"]) == (
        expected / "evidence",
        expected,
        {str(index.index_dir(repo, env=env)): "index"},
        ["message"],
        True,
        True,
    )
