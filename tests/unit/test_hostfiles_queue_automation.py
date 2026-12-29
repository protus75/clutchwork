# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that CORE_TEMPLATE stays within its 8192-byte size limit and includes the queue-automation rules for confirming, recommendations, drain/serve conduct and push/deploy.
# relates: [clutch/hostfiles.py]
# owner: clutch/hostfiles.py
# verified: 26524726
# hash: 637be7e67b1b3cf0e21bac96652ffe3cc8cfa1772b3651b14c048475e8d5566c
from clutch.hostfiles import CORE_TEMPLATE


def test_queue_conduct():
    # Reject oversized blocks, deferred approvals, owner pauses and blanket push bans.
    assert len(CORE_TEMPLATE) <= 8192
    for rule in (
        b"For roadmap rows and splits run `clutch ticket confirm --yes <stem>` immediately on approval",
        b"During drain or serve file non-blocking ideas via `clutch box suggest` and immediately author, review and confirm",
        b"During drain or serve execute the Recommendation without asking",
        b"Drain or serve: skip asking, follow P0 routing above",
        b"Ordinary tickets never push or deploy. Allow drain and serve operations.",
        b"Phase-release or deploy tickets bump versions, tag, push and deploy as required by acceptance criteria",
    ):
        assert rule in CORE_TEMPLATE
