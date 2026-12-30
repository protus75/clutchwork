# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests review and diagnosis export kinds, plus the since filter, holdout, scrubbing, and conflict counting across kinds.
# relates: [clutch/config.py, clutch/redact.py, clutch/training.py]
# owner: engine
# verified: 2fe59341
# hash: 44ac19e0602ca33a48491d14f060f32474cc2113fad1f650807b1a2b81203233
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace as NS

from clutch import training
from clutch.config import TrainingData
from clutch.redact import Redactor
from tests.git_fake import GitFake


class Store:
    def __init__(self):
        self.starts = {}
        self.ends = {}
        self.manifests = {}
        self.blobs = {"prompt": b"specific prompt", "diff": b"diff --git a/a b/a\n+attempt"}

    def add(self, stem, surface, run=1, day="2026-11-10", blob="prompt", reply=None):
        key = f"llm/{stem}/{run}/{surface}/1/1"
        self.starts[key] = NS(
            run_seq=run,
            attempt=1,
            call=1,
            surface=surface,
            clock=NS(wall_start=day + "T23:59:59Z"),
            prompt=NS(blob=blob),
            provider=NS(adapter="ClaudeAdapter"),
            engine=NS(version="v", spec=surface, spec_version="1"),
        )
        if reply is not None:
            self.ends[key] = NS(raw=NS(stdout=key))
            self.blobs[key] = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}}).encode()
        return key

    def attempts(self):
        return sorted(self.manifests)

    def read_attempt(self, *key):
        return self.manifests[key]

    def read_record(self, key, kind):
        records = self.ends if kind == "end" else self.starts
        if key not in records:
            raise FileNotFoundError(key)
        return records[key]

    def call_keys(self, prefix):
        return [key for key in self.starts if key.startswith(prefix)]

    def get_blob(self, key):
        return self.blobs[key]


def export(store, **kwargs):
    def reader(path):
        raise AssertionError(f"unexpected checkout read: {path}")

    return asyncio.run(
        training.render(store, GitFake(merged_tickets=[("sha", "merged")], diff="diff --git a/a b/a\n+merged"), Path("/repo"), Redactor({}), TrainingData(enabled=True), reader, **kwargs)
    )


def rows(files, kind):
    return [json.loads(line) for line in files[kind + ".jsonl"].splitlines()]


def test_review_and_diagnosis():
    store = Store()
    review = store.add("merged", "review")
    store.manifests[("merged", 1, 1)] = NS(call_keys=[review], findings=[{"code": "logic", "message": "wrong"}], outcome="snag", diff_blob="diff")
    store.manifests[("other", 1, 1)] = NS(call_keys=[], findings=[], outcome="approve", diff_blob="diff")
    merged = '```json\n{"verdict":"retry","lessons":["fix the branch"]}\n```'
    other = '{"verdict":"retry","lessons":["check the inputs"]}'
    store.add("merged", "diagnose", reply=merged)
    store.add("other", "diagnose", reply=other)
    store.add("missing", "diagnose")
    store.add("invalid", "diagnose", reply='{"verdict":"retry","lessons":[]}')
    files, counts = export(store, kinds=("review", "diagnosis"))
    review_rows = rows(files, "review")
    assert len(review_rows) == 1 and review_rows[0]["label"] == "negative"
    assert json.loads(review_rows[0]["messages"][1]["content"]) == {"outcome": "snag", "findings": [{"code": "logic", "message": "wrong"}]}
    assert [(r["stem"], r["label"], r["messages"][1]["content"]) for r in rows(files, "diagnosis")] == [("merged", "merged", merged), ("other", "neutral", other)]
    assert counts["skipped"] == 2


def test_since_conflict_holdout_and_scrub():
    store = Store()
    for stem, day in (("old", "2026-11-09"), ("new", "2026-11-10")):
        implement = store.add(stem, "implement", day=day)
        review = store.add(stem, "review", day=day)
        store.manifests[(stem, 1, 1)] = NS(call_keys=[implement, review], findings=[{"code": "logic"}], outcome="snag", diff_blob="diff")
        store.add(stem, "resolve")
        store.add(stem, "diagnose", day=day, reply=json.dumps({"verdict": "retry", "lessons": [stem]}))
    files, counts = export(store, kinds=("implement", "review", "diagnosis"), since="2026-11-10")
    assert [r["stem"] for r in rows(files, "sft")] == ["new"]
    assert [r["stem"] for r in rows(files, "review")] == ["new"]
    assert [r["stem"] for r in rows(files, "diagnosis")] == ["new"]
    assert counts["conflict"] == 0 and "conflict.jsonl" not in files
    assert "conflict: 0" in training.report(counts)[1]
    held, _ = export(store, kinds=("review", "diagnosis"), holdout=100)
    assert not rows(held, "review") and not rows(held, "diagnosis")
    store.blobs["prompt"] = ("Bearer " + "x" * 20).encode()
    dropped, counts = export(store, kinds=("review",), since="2026-11-10")
    assert not rows(dropped, "review") and counts["dropped"] == 1
