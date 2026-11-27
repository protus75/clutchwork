# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test testreport reader
# relates: [clutch/testreport.py]
# owner: clutch/testreport.py
# verified: 8cedb72b
# hash: 7d603ee2904c58d4036f20dc6bbaac9c40d139d23960d12b9d21d627333de44f
import json

import pytest

from clutch.testreport import ResultsInvalid, read_results


def test_valid_results():
    data = {"schema_version": 3, "elapsed": 0.5, "tests": {"test_a": "failed", "test_b": "skipped"}, "seconds": {"test_a": 0.0, "test_b": 1.5}}
    result = read_results(json.dumps(data))
    assert result.tests == data["tests"]
    assert result.seconds == data["seconds"]


def test_schema_2_refused():
    for extra in ({}, {"elapsed": 0.5}):
        with pytest.raises(ResultsInvalid):
            read_results(json.dumps({"schema_version": 2, "tests": {"a": "passed"}, "seconds": {"a": 1.0}, **extra}))


@pytest.mark.parametrize(
    "data",
    [
        {"schema_version": 3, "elapsed": 0.5, "tests": {"test_a": "passed"}},
        {"schema_version": 3, "elapsed": 0.5, "tests": {"test_a": "passed"}, "seconds": {"test_b": 1.0}},
        {"schema_version": 3, "elapsed": 0.5, "tests": {"test_a": "passed"}, "seconds": []},
        *[{"schema_version": 3, "elapsed": 0.5, "tests": {"test_a": "passed"}, "seconds": {"test_a": value}} for value in (-1.0, float("nan"), float("inf"), True, 1)],
        {"schema_version": 3, "tests": {"test_a": "passed"}, "seconds": {"test_a": 1.0}},
        *[{"schema_version": 3, "tests": {"test_a": "passed"}, "seconds": {"test_a": 1.0}, "elapsed": value} for value in (-1.0, float("nan"), float("inf"), True, 1)],
        {"schema_version": 3, "tests": {"test_a": "passed"}, "seconds": {"test_a": 1.0}, "elapsed": 0.5, "extra": 1},
        {"schema_version": 4, "tests": {"test_a": "passed"}, "seconds": {"test_a": 1.0}, "elapsed": 0.5},
        {"schema_version": 1, "tests": {"test_a": "passed"}, "seconds": {"test_a": 1.0}},
        {"schema_version": 1, "tests": {"test_a": "passed"}},
        {"schema_version": 1, "tests": []},
        {"schema_version": 1, "tests": {" ": "passed"}},
        {"schema_version": 1, "tests": {"test_a": "error"}},
        [],
    ],
)
def test_invalid_results(data):
    with pytest.raises(ResultsInvalid):
        read_results(json.dumps(data))


def test_invalid_json():
    with pytest.raises(ResultsInvalid):
        read_results("{")
