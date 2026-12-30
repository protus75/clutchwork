# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for host ticket-lint hygiene checks: review.ticket_lint config parsing and validation, check execution and failure findings, secret-stripped kwargs, and refusal of failing tickets in intake and lint_tickets.
# relates: [clutch/config.py, clutch/tickets.py, tests/config_fixture.py, tests/unit/test_intake_plan.py]
# owner: engine
# verified: bc1825a8
# hash: 68d113cd3e61167e79cf336525ecc162e125539e8fa31a24d529b386df0f5e0b
from types import SimpleNamespace as NS

import pytest

from clutch import tickets
from clutch.config import ConfigError, Review, TicketLintCheck, load_config
from tests.config_fixture import build_config
from tests.git_fake import GitFake


def test_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(build_config())
    assert load_config(None, cwd=tmp_path).review.ticket_lint == []
    text = build_config().replace("review: {}", "review: {ticket_lint: [{code: hygiene, argv: [check]}]}")
    path.write_text(text)
    check = load_config(None, cwd=tmp_path).review.ticket_lint[0]
    assert (check.code, check.argv) == ("hygiene", ["check"])
    for invalid in ('{code: " ", argv: [check]}', "{code: hygiene, argv: []}", "{code: hygiene, argv: check}"):
        path.write_text(build_config().replace("review: {}", f"review: {{ticket_lint: [{invalid}]}}"))
        with pytest.raises(ConfigError):
            load_config(None, cwd=tmp_path)


@pytest.mark.asyncio
async def test_execution(tmp_path):
    check = TicketLintCheck(code="host", argv=["check", "--fast"])
    calls = []

    class Exec:
        async def run(self, argv, **kwargs):
            calls.append((argv, kwargs))
            if len(calls) == 3:
                raise TimeoutError("late")
            return (0, "", "") if len(calls) == 1 else (4, "", "bad bytes")

    executor = Exec()
    rel = "tickets/sample/ticket.md"

    async def run():
        return await tickets.run_ticket_lint_checks(tmp_path, rel, [check], exec_=executor, env={"A": "b"})

    assert await run() == []
    failure = await run()
    error = await run()
    assert (failure[0].code, failure[0].path, failure[0].message) == ("host", rel, "Ticket hygiene check failed: bad bytes")
    assert (error[0].code, error[0].path, error[0].message) == ("host", rel, "Ticket hygiene check failed: TimeoutError: late")
    assert calls[0] == (["check", "--fast", rel], {"cwd": tmp_path, "env": {"A": "b"}, "timeout": 30.0})


def test_kwargs():
    assert tickets.ticket_lint_kwargs(NS()) == {}
    check = TicketLintCheck(code="host", argv=["check"])
    config = NS(review=Review(ticket_lint=[check]), providers=[], release=NS(pypi_token="TOKEN"))
    executor = object()
    result = tickets.ticket_lint_kwargs(NS(config=config, exec_=executor, env={"TOKEN": "secret", "SAFE": "yes"}))
    assert result == {"ticket_lint": [check], "exec_": executor, "env": {"SAFE": "yes"}}


@pytest.mark.asyncio
async def test_lint(tmp_path):
    path = tmp_path / "tickets/sample/ticket.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\npriority: P2\n---\ncontent")
    check = TicketLintCheck(code="host", argv=["check"])
    config = NS(review=Review(ticket_lint=[check]), providers=[], release=NS(pypi_token="TOKEN"), state_dir=tmp_path / "state", drain=NS(max_ticket_minutes=90))

    checkout = NS(repo=tmp_path, config=config, git=GitFake(status_porcelain=AssertionError("lint must not inspect pending edits")), journal=NS(read=lambda: []), env={}, exec_=object())
    finding = tickets.Finding(code="host", path="tickets/sample/ticket.md", message="bad", paved_road="fix")

    async def hygiene(*args, **kwargs):
        return [finding]

    async def passing(*args, **kwargs):
        return []

    def validate(stem, text, repo):
        # A pre-validation stamp would hide missing state and source fields.
        assert text == "---\npriority: P2\n---\ncontent"
        return NS(frontmatter=NS(kind="chore"), stuck_minutes=10)

    kwargs = dict(
        admission_facts_fn=lambda events: None,
        lint_admission_fn=lambda *args: NS(outcome="allow"),
        validate_fn=validate,
        lint_fn=lambda *args: [],
        evidence_fn=lambda *args, **kw: [],
        stuck_ceiling_fn=lambda *args: None,
    )
    failed = await tickets.lint_tickets(checkout, hygiene_fn=hygiene, **kwargs)
    passed = await tickets.lint_tickets(checkout, hygiene_fn=passing, **kwargs)
    assert (failed["exit_code"], failed["findings"]) == (1, [{"path": "tickets/sample/ticket.md", "code": "host", "message": "bad", "paved_road": "fix"}])
    assert (passed["exit_code"], passed["valid"]) == (0, 1)
