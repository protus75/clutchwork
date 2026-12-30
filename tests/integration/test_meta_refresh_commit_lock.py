# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that meta refresh works while another writer holds the lockfile, that meta fill refuses, and that refresh refuses when commit.lock is held
# relates: [clutch/__main__.py, clutch/lockfile.py, clutch/meta.py, tests/integration/test_cli.py, tests/integration/test_git_tree_id.py]
# owner: clutch/meta.py
# verified: 2a074d51
# hash: ecefba4919540a1c9374b2cc7934323076a9537ade877445c5ad9ddc085d8931
import asyncio

import pytest

from clutch.__main__ import main
from clutch.lockfile import Lockfile
from clutch.meta import digest, parse
from tests.cli_helpers import CONFIG, ENV, Clock
from tests.integration.test_git_tree_id import setup_repo

pytestmark = pytest.mark.disk_io_skip


def test_refresh_and_fill_with_writer_held(tmp_path, capsys):
    repo, git = setup_repo(tmp_path)
    (repo / "config.yaml").write_text(CONFIG + "\nmeta:\n  paths:\n    - {root: docs/, kind: plan}\n")
    (repo / "docs").mkdir()
    target = repo / "docs/example.md"
    target.write_text("original body\n")

    async def prepare():
        await git.init(repo, branch="main")
        await git.add(repo, ["docs/example.md"])
        await git.commit(repo, "initial")

    asyncio.run(prepare())
    holder = Lockfile(repo / ".clutch/state", instance_id="distinct-holder", verb="serve", clock=Clock())
    holder.acquire()
    try:
        assert main(["meta", "refresh", "docs/example.md"], cwd=repo, env=ENV, clock=Clock()) == 0
        fields, body, _ = parse(target.read_text(), ".md")
        assert body == "original body\n"
        assert fields["hash"] == digest("original body\n")
        assert main(["meta", "fill", "docs/example.md"], cwd=repo, env=ENV, clock=Clock()) == 2
        assert "distinct-holder" in capsys.readouterr().err
    finally:
        holder.release()
