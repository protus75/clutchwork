# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the retired file-intake symbols are gone from clutch.tickets and clutch.status, and that lint_tickets, run_admission and review_admission no longer take intake parameters.
# relates: [clutch/status.py, clutch/tickets.py]
# owner: engine
# verified: bc1825a8
# hash: ddef46fff71e6300a4cfec2b3e2e8ccf0c13763b8f180ddfe7f871d20c1f6f86
import inspect

from clutch import status, tickets


def test_tickets_and_status_intake_symbols_removed():
    # Catch leftover imports or stubs even if the callers have disappeared.
    for name in ("intake", "intake_pending", "_intake_plan_stem", "_intake_claims", "_intake_stray", "_pending", "IntakeResult", "IntakeRefused"):
        assert not hasattr(tickets, name), name
    assert not hasattr(status, "intake_stray_admission")

    # Unused optional parameters would still let callers pass obsolete decisions.
    for function, removed in (
        (tickets.lint_tickets, {"pending_fn", "porcelain_fn", "intake_claims_fn"}),
        (status.run_admission, {"intake_decision", "stray"}),
        (status.review_admission, {"intake_decision", "stray", "pending"}),
    ):
        assert not removed.intersection(inspect.signature(function).parameters), function.__name__
