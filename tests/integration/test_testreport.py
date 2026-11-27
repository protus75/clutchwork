# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the clutch.testreport pytest plugin's schema-2 results file (per-test outcomes and seconds, under xdist too) and the validation of results files by read_results.
# relates: [clutch/testreport.py]
# owner: clutch/testreport.py
# verified: 8cedb72b
# hash: f032addc1c10d3e11c1620b11df5188ff63ab53d2a22414e909127f06706b6b6
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch.testreport import ResultsInvalid, pytest_sessionfinish, read_results

pytestmark = pytest.mark.disk_io_skip

pytest_plugins = ["pytester"]


@pytest.fixture
def inner_tests(pytester, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]), prepend=os.pathsep)
    pytester.makepyfile(
        test_a="""
        import pytest

        @pytest.fixture
        def broken_teardown():
            yield
            raise RuntimeError("teardown")

        class TestC:
            def test_m(self):
                pass

        def test_fail():
            assert False

        def test_skip():
            pytest.skip("skip")

        def test_teardown(broken_teardown):
            pass
    """
    )
    return pytester


@pytest.mark.parametrize("workers", ["0", "2"])
def test_reports_all_phases_and_nodeids(inner_tests, workers):
    result = inner_tests.runpytest_subprocess("-p", "clutch.testreport", "--clutch-results", "r.json", "-n", workers)
    assert result.ret == 1
    data = json.loads((inner_tests.path / "r.json").read_text())
    assert data["schema_version"] == 3
    assert data["tests"] == {
        "test_a.py::TestC::test_m": "passed",
        "test_a.py::test_fail": "failed",
        "test_a.py::test_skip": "skipped",
        "test_a.py::test_teardown": "failed",
    }
    assert data["seconds"].keys() == data["tests"].keys()
    result = read_results(json.dumps(data))
    assert result.tests == data["tests"] and result.seconds == data["seconds"]


def test_no_option_writes_no_file(inner_tests):
    result = inner_tests.runpytest_subprocess("-p", "clutch.testreport", "-n", "0")
    result.assert_outcomes(passed=2, failed=1, skipped=1, errors=1)
    assert not (inner_tests.path / "r.json").exists()


def test_worker_does_not_write(tmp_path):
    path = tmp_path / "r.json"
    config = SimpleNamespace(workerinput={}, getoption=lambda name: str(path))
    pytest_sessionfinish(SimpleNamespace(config=config), 0)
    assert not path.exists()


def test_read_schema_3():
    data = {"schema_version": 3, "elapsed": 2.0, "tests": {"test_a": "failed"}, "seconds": {"test_a": 1.5}}
    assert read_results(json.dumps(data)).tests == {"test_a": "failed"}
    assert read_results(json.dumps(data)).seconds == {"test_a": 1.5}


@pytest.mark.parametrize(
    "data",
    [
        {"schema_version": 2, "tests": {}},
        {"schema_version": 2, "tests": {"test_a": "passed"}, "seconds": {"test_b": 1.0}},
        {"schema_version": 2, "tests": {"test_a": "passed"}, "seconds": {"test_a": -1.0}},
        {"schema_version": 2, "tests": {"test_a": "passed"}, "seconds": {"test_a": float("nan")}},
        {"schema_version": 2, "tests": {"test_a": "passed"}, "seconds": {"test_a": True}},
        {"schema_version": 3, "tests": {}, "seconds": {}},
        {"schema_version": "1", "tests": {}},
        {"schema_version": True, "tests": {}},
        {"schema_version": 1, "tests": {"test_a": "passed"}},
        {"schema_version": 1, "tests": {"test_a": "error"}},
        {"schema_version": 1, "tests": {"  ": "passed"}},
        {"schema_version": 1, "tests": {}, "extra": 1},
        {"schema_version": 1, "tests": []},
    ],
)
def test_invalid_results(data):
    with pytest.raises(ResultsInvalid):
        read_results(json.dumps(data))


def test_invalid_json():
    with pytest.raises(ResultsInvalid):
        read_results("{")
