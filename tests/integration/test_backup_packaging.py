"""Check the installed backup contract against its owners."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the backup extra in pyproject.toml and uv.lock, the Config/Backup field inventory, and the Google Drive backup section of the training guide all agree with their owners.
# relates: [clutch/config.py, tests/integration/test_host_contract.py]
# owner: engine
# verified: 690cd7b0
# hash: c13757c649391836acece8753469fa02ed39cd029c93dc308f8ac30273a02024

import tomllib
from pathlib import Path

import yaml

from clutch.config import Backup, Config
from tests.integration.test_host_contract import block, inventory

ROOT = Path(__file__).resolve().parents[2]


def test_backup_extra():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["optional-dependencies"]["backup"] == ["rclone-bin"]


def test_backup_lock():
    packages = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    clutchwork = next(pkg for pkg in packages if pkg["name"] == "clutchwork")
    assert clutchwork["optional-dependencies"]["backup"] == [{"name": "rclone-bin"}]


def test_backup_inventory():
    rows = yaml.safe_load(block("config-fields"))
    for model in (Config, Backup):
        inventory(model, rows[model.__name__])


def test_backup_guide():
    guide = (ROOT / "clutch/docs/host-training.md").read_text().split("## Google Drive backup\n")[1].split("\n## ")[0]
    for phrase in ("clutch backup install", "clutch backup setup", "clutch backup probe", "clutch backup run", "drive.file"):
        assert phrase in guide
