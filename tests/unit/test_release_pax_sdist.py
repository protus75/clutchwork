"""Validate every source archive before reporting or uploading a build."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that release publish uploads a pax sdist and refuses any invalid source archive (GNU, v7, non-gzip, truncated or short header) before reporting or uploading.
# relates: [clutch/runner.py, tests/unit/test_release_publish.py]
# owner: engine
# verified: ea4fc926
# hash: a73c9865c89703fd74a520bb555f4485d5b3a0adf5af3f4f44837334cb90bd6a

import gzip
import tarfile

import pytest

from clutch.runner import Refusal
from tests.unit.test_release_publish import ARTIFACTS, DIST, invoke, sdist, setup


def test_pax_sdist_reaches_upload():
    cfg, process, git, fs = setup(True)
    invoke(cfg, process, git, fs)
    assert process.calls[-1][0] == ["uv", "publish", *map(str, ARTIFACTS)]


@pytest.mark.parametrize("upload", [True, False])
@pytest.mark.parametrize(
    "invalid",
    [
        sdist(tarfile.GNU_FORMAT),
        gzip.compress(bytes(512)),
        b"broken",
        sdist()[:-8],
        gzip.compress(gzip.decompress(sdist())[:511]),
    ],
    ids=["gnu", "v7", "non-gzip", "truncated-gzip", "short-header"],
)
def test_refuses_invalid_second_sdist(upload, invalid):
    name = "other.tar.gz"
    cfg, process, git, fs = setup(upload, entries=[ARTIFACTS[-1].name, name])
    archives = {ARTIFACTS[-1]: sdist(), DIST / name: invalid}
    fs.read_bytes = archives.__getitem__
    with pytest.raises(Refusal, match=r"other\.tar\.gz.*upgrade uv / uv_build \(>=0\.14\.0\).*pax tar format.*clutch release publish"):
        invoke(cfg, process, git, fs)
    assert all(argv[:2] != ["uv", "publish"] for argv, _ in process.calls)
