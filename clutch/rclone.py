"""Isolated rclone commands. Never include process output in errors."""

import shutil
from collections.abc import Mapping
from pathlib import Path

from clutch.seams import ExecutableNotFound, ProcessExec


class RcloneError(Exception):
    pass


class DirectoryMissing(RcloneError):
    pass


class RcloneNotFound(RcloneError):
    pass


_MISSING = "rclone binary not found; run `clutch backup install` or install `clutchwork[backup]`"


def resolve_rclone_binary(*, finder=None, which=shutil.which) -> str:
    try:
        if finder is None:
            import rclone_bin

            finder = rclone_bin.get_rclone_path
        binary = finder()
    except ImportError, AttributeError:
        binary = None
    if path := binary or which("rclone"):
        return str(path)
    raise RcloneNotFound(_MISSING)


class Rclone:
    def __init__(self, exec_: ProcessExec, *, config_path: Path, env: Mapping[str, str], binary: str | Path | None = None, cwd: Path | None = None, timeout: float = 300.0):
        self.exec_, self.config_path, self.env = exec_, config_path, env
        self.binary = str(binary) if binary is not None else resolve_rclone_binary()
        self.cwd, self.timeout = cwd, timeout

    async def _run(self, *args: str, with_config: bool = True) -> str:
        argv = [self.binary, *(["--config", str(self.config_path)] if with_config else []), *args]
        try:
            rc, out, err = await self.exec_.run(argv, cwd=self.cwd or Path.cwd(), env=dict(self.env), timeout=self.timeout)
        except ExecutableNotFound:
            raise RcloneNotFound(_MISSING) from None
        if rc:
            if args[0] == "lsf" and rc == 3:
                raise DirectoryMissing("remote directory not found")
            if args[0] == "copyto" and "immutable" in err.lower():
                raise RcloneError("immutable conflict")
            raise RcloneError(f"rclone {args[0]} failed (exit {rc})")
        return out

    async def version(self) -> str:
        return (await self._run("version", with_config=False)).strip()

    async def reconnect(self, remote_name: str) -> str:
        return await self._run("config", "reconnect", remote_name + ":", "--auto-confirm")

    async def mkdir(self, remote_path: str) -> None:
        await self._run("mkdir", remote_path)

    async def lsd(self, remote_path: str) -> list[str]:
        return (await self._run("lsd", remote_path)).splitlines()

    async def lsf(self, remote_path: str, *, files_only: bool = True) -> list[str]:
        return (await self._run("lsf", remote_path, *(["--files-only"] if files_only else []))).splitlines()

    async def cat(self, remote_path: str) -> bytes:
        return (await self._run("cat", remote_path)).encode()

    async def copyto(self, local_path: Path, remote_path: str, *, immutable: bool = True, ignore_existing: bool = True) -> None:
        if not (immutable or ignore_existing):
            raise RcloneError("copyto requires overwrite protection")
        await self._run("copyto", str(local_path), remote_path, *(["--immutable"] if immutable else []), *(["--ignore-existing"] if ignore_existing else []))
