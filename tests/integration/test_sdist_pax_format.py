"""Keep the build backend on the POSIX sdist release line."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Pins the pyproject.toml build backend to uv_build>=0.14.0,<0.15 so source archives are built in POSIX pax tar format.
# relates: [pyproject.toml]
# owner: engine
# verified: ea4fc926
# hash: 5d1c34d70a124f29036201190ee1c7239cefcd89bdb3806c1c0130aee8ed7cd3

import tomllib
from pathlib import Path


def test_sdist_backend_pin():
    project = Path(__file__).resolve().parents[2] / "pyproject.toml"
    assert tomllib.loads(project.read_text())["build-system"]["requires"] == ["uv_build>=0.14.0,<0.15"]
