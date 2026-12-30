# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests ticket validation grammar, intake commits and source stamping, bug evidence rules, per-kind templates, and the `ticket new` skeleton and evidence copying.
# relates: [clutch/__init__.py, clutch/__main__.py, clutch/git.py, clutch/journal.py, clutch/runner.py, clutch/seams.py, clutch/stages.py, clutch/tickets.py]
# owner: clutch/tickets.py
# verified: bc1825a8
# hash: a8e52e16cb5fa70c6d60b627a04136d4bbebca09ac98f7ff7f8aa89b39f624fd
import asyncio
import re
from pathlib import Path

import pytest

from clutch.git import Git
from clutch.journal import Journal
from clutch.seams import SubprocessExec
from clutch.tickets import (
    TicketInvalid,
    depends_cycle,
    template,
    validate_ticket,
)
from tests.fakes import FakeClock as Clock

pytestmark = pytest.mark.disk_io_skip

ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": "/nonexistent",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}

FRONT = "---\npriority: P2\nkind: feature\n---\n"

BODY = """
## Depends on
none

## Context
- clutch/thing.py

## Goal / Why
`clutch thing` prints ok. Operators need it.

## Boundary contract
none
- reason: unchanged behavior

## Scope in / Scope out
In: the verb. Out: everything else.

## Scope fence
- clutch/thing.py
- tests/test_thing.py

## Acceptance criteria
1. `uv run pytest tests/test_thing.py` exits 0.
2. `clutch/thing.py` exposes `thing()`.

## Verification
```
uv run pytest tests/test_thing.py
```

## Definition of rejected
The verb needs a new dependency.

## Time budget
- expected: 20m
- stuck: 40m
"""

VALID = FRONT + BODY


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def repo(tmp_path: Path):
    g = Git(SubprocessExec(), env=ENV, timeout=30.0)
    root = tmp_path / "repo"
    (root / "clutch").mkdir(parents=True)
    (root / "specs").mkdir()
    (root / "clutch" / "thing.py").write_text("")
    (root / "specs" / "review.md").write_text("spec\n")

    async def seed():
        await g.init(root, branch="main")
        await g.add(root, ["clutch", "specs"])
        await g.commit(root, "base")

    run(seed())
    return root, g, Journal(tmp_path / "state", Clock())


def write(root: Path, stem: str, text: str) -> Path:
    path = root / "tickets" / stem / "ticket.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def complete(text: str) -> str:
    """Complete the human ticket fixture."""
    return text if "source:" in text else text.replace("---\npriority", "---\nstate: confirmed\nsource: human\npriority")


def refusal(root, text, stem="t-one"):
    write(root, stem, text)
    text = complete(text)
    with pytest.raises(TicketInvalid) as e:
        validate_ticket(stem, text, root)
    return e.value.findings


def messages(findings) -> str:
    return "\n".join(f"{f.message} || {f.paved_road}" for f in findings)


def bug_text():
    return (
        VALID.replace("- tests/test_thing.py", "- tests/")
        .replace("kind: feature", "kind: bug")
        .replace("## Time budget", "## Regression\n```\nuv run python tests/test_thing.py\n```\n- carries: tests/\n\n## Time budget")
    )


def evidence_file(root, stem="t-bug", name="failure.txt"):
    path = root / "tickets" / stem / "evidence" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("observed failure\n")
    return path


def test_valid_ticket_validates(repo):
    root, g, journal = repo
    ticket = validate_ticket("t-one", VALID.replace("---\npriority", "---\nstate: draft\nsource: human\npriority"), root)
    assert ticket.verification == (("uv", "run", "pytest", "tests/test_thing.py"),)
    assert (ticket.expected_minutes, ticket.stuck_minutes) == (20, 40)
    assert ticket.frontmatter.agent_tier == ticket.frontmatter.agent_effort == "medium"


def test_bad_schema_ticket_is_refused_with_paved_road(repo):
    root, g, journal = repo
    bad = VALID.replace("priority: P2", "priority: urgent\ntags: [ui]")
    path = write(root, "t-bad", bad)

    findings = refusal(root, bad, "t-bad")
    assert {f.code for f in findings} == {"ticket_schema"}
    text = messages(findings)
    assert "priority" in text and "tags" in text
    assert all(f.paved_road.strip() for f in findings)
    assert "frontmatter carries only state, source, priority, kind" in findings[0].paved_road
    assert path.read_text() == bad  # untouched, uncommitted
    assert run(g.status_porcelain(root)).startswith("?? tickets/")
    assert journal.read() == []


# --- the rest of the section 13 grammar ------------------------------------------------------


@pytest.mark.parametrize("stuck", [19, 20, 21])
def test_time_budget_stuck_must_exceed_expected(repo, stuck):
    root, _, _ = repo
    text = complete(VALID.replace("- stuck: 40m", f"- stuck: {stuck}m"))
    if stuck <= 20:
        [finding] = refusal(root, text)
        assert finding.code == "ticket_schema"
        assert finding.path == "tickets/t-one/ticket.md"
        assert "Time budget" in finding.message
        assert f"stuck: {stuck}m" in finding.message
        assert "expected: 20m" in finding.message
        assert finding.paved_road == "set stuck greater than expected (the stage deadline is the stuck budget)"
    else:
        ticket = validate_ticket("t-one", text, root)
        assert (ticket.expected_minutes, ticket.stuck_minutes) == (20, stuck)


@pytest.mark.parametrize(
    ("old", "new", "needle"),
    [
        ("- clutch/thing.py\n\n## Goal", "- clutch/specs/review.md\n\n## Goal", "prompt spec"),
        ("- clutch/thing.py\n\n## Goal", "- clutch/later.py\n\n## Goal", "does not exist"),
        ("- clutch/thing.py\n\n## Goal", "- ../etc/passwd\n\n## Goal", "repo-relative"),
        ("## Depends on\nnone", "## Depends on\n- ghost", "does not resolve"),
        ("## Depends on\nnone", "## Depends on\n- t-one", "self-edge"),
        ("## Definition of rejected\nThe verb needs a new dependency.\n", "", "Definition of rejected"),
        ("## Goal / Why", "## Notes\nhi\n\n## Goal / Why", "unknown body section"),
        ("- expected: 20m\n- stuck: 40m", "- expected: 20 minutes\n- stuck: 40m", "Time budget"),
        ("uv run pytest tests/test_thing.py\n", "uv run pytest 'unterminated\n", "argv-parseable"),
        ("```\nuv run pytest tests/test_thing.py\n```", "`uv run pytest`", "fenced command block"),
        ("exits 0.", "exits 0 and the code is cleaner.", "unmeasurable"),
        ("2. `clutch/thing.py` exposes `thing()`.", "2. The thing works.", "names no check"),
        ("kind: feature", "kind: bug", "no `## Regression`"),
        ("## Time budget", "## Regression\n```\npytest\n```\n- carries: tests/\n\n## Time budget", "non-bug"),
        ("## Time budget", "## Exit-read window\n- nonsense\n\n## Time budget", "unknown body section"),
        ("kind: feature", "kind: feature\ngate_bypass: [{code: vibes, reason: x}]", "gate_bypass"),
    ],
)
def test_grammar_refusals(repo, old, new, needle):
    root, _, _ = repo
    assert old in VALID
    findings = refusal(root, VALID.replace(old, new))
    assert needle in messages(findings)
    assert all(f.code == "ticket_schema" and f.paved_road for f in findings)


def test_bug_ticket_with_regression_validates(repo):
    root, _, _ = repo
    text = (
        VALID.replace("- tests/test_thing.py", "- tests/")
        .replace("kind: feature", "kind: bug\nstate: draft\nsource: human")
        .replace("## Time budget", "## Regression\n```\nuv run python tests/test_thing.py\n```\n- carries: tests/\n\n## Time budget")
    )
    write(root, "t-one", text)
    evidence_file(root, stem="t-one")
    ticket = validate_ticket("t-one", text, root)
    assert ticket.frontmatter.kind == "bug"
    assert ticket.regression == ("uv", "run", "python", "tests/test_thing.py")
    assert ticket.carries == ("tests/",)


@pytest.mark.parametrize("prefix", ["tests/", "tests/regress_x.py", "fixture/data.json", "nested/test/data.json"])
def test_bug_carries_test_prefix_validates(repo, prefix):
    root, _, _ = repo
    text = complete(bug_text().replace("- carries: tests/", f"- carries: {prefix}"))
    evidence_file(root)
    assert validate_ticket("t-bug", text, root).carries == (prefix,)


def test_bug_carries_implementation_prefix_is_refused(repo):
    root, _, _ = repo
    prefix = "vscode-clutchwork/media/graph.js"
    text = bug_text().replace("- carries: tests/", f"- carries: {prefix}")
    [finding] = refusal(root, text, stem="t-bug")
    assert prefix in finding.message
    assert "tests/" in finding.paved_road


@pytest.mark.parametrize(
    "regression",
    [
        "```\n```\n- carries: tests/",
        "```\ntrue\nfalse\n```\n- carries: tests/",
        "```\ntrue\n```",
        "```\ntrue\n```\n- carries: ../tests",
        "```\ntrue\n```\n- carries: /tests",
        '```\n""\n```\n- carries: tests/',
    ],
)
def test_regression_grammar_is_closed(repo, regression):
    root, _, _ = repo
    text = complete(VALID.replace("kind: feature", "kind: bug").replace("## Time budget", f"## Regression\n{regression}\n\n## Time budget"))
    assert "Regression" in messages(refusal(root, text))


def test_on_demand_must_be_fenced_existing_and_not_context(repo):
    root, _, _ = repo
    base = VALID.replace("## Goal / Why", "## On-demand\n- {}\n\n## Goal / Why")
    (root / "clutch" / "big.py").write_text("")
    assert "not covered" in messages(refusal(root, base.format("clutch/big.py")))
    fenced = base.replace("- tests/test_thing.py", "- tests/test_thing.py\n- clutch/big.py")
    assert "also in `## Context`" in messages(refusal(root, fenced.format("clutch/thing.py")))
    ok = fenced.format("clutch/big.py").replace("---\npriority", "---\nstate: draft\nsource: human\npriority")
    write(root, "t-one", ok)
    assert validate_ticket("t-one", ok, root).on_demand == ("clutch/big.py",)


def test_reserved_and_malformed_stems_are_refused(repo):
    root, _, _ = repo
    assert "reserved" in messages(refusal(root, VALID, stem="retro"))
    assert "kebab-case" in messages(refusal(root, VALID, stem="Bad_Stem"))


def test_dependency_cycle_is_refused(repo):
    root, g, journal = repo
    write(root, "t-a", VALID)
    # t-b depends on t-a, then t-a is edited to depend on t-b: the edit closes a cycle.
    write(root, "t-b", VALID.replace("## Depends on\nnone", "## Depends on\n- t-a"))
    a = (root / "tickets" / "t-a" / "ticket.md").read_text().replace("## Depends on\nnone", "## Depends on\n- t-b")
    write(root, "t-a", a)
    assert "cycle: t-a -> t-b -> t-a" in messages(refusal(root, a, "t-a"))
    assert depends_cycle("x", {"x": ["y"], "y": ["z"]}) is None


@pytest.mark.parametrize("kind", ["feature", "bug", "chore"])
def test_template_per_kind(tmp_path, kind):
    text = template(kind)
    assert "## Boundary contract" in text
    assert ("## Regression" in text) == (kind == "bug")
    samples = {
        "none or bullets of existing ticket stems": "none",
        "existing repo-relative read-first path": "src/thing.py",
        "declare boundaries or none with a reason": "none\n- reason: no behavior changes",
        "observable outcome and why it matters": "The command prints ok for operators.",
        "what changes and what stays outside this ticket": "In: the command. Out: other commands.",
        "repo-relative writable path prefix": "src/thing.py",
        "measurable outcome naming a check in backticks": "`uv run pytest` exits 0.",
        "argv command that exits 0": "uv run pytest",
        "outcome that rejects the branch": "The command needs a new dependency.",
        "estimated integer minutes": "10",
        "larger deadline in integer minutes": "20",
        "one argv command emitting the regression_result JSON protocol": "uv run python tests/reproduce.py",
        "test or fixture path prefix needed by the command": "tests/reproduce.py",
    }
    filled = re.sub(r"<([^<>]+)>", lambda match: samples[match[1]], text)
    assert "<" not in filled
    (tmp_path / "src").mkdir()
    (tmp_path / "src/thing.py").write_text("")
    if kind == "bug":
        evidence_file(tmp_path, stem="t-template")
    ticket = validate_ticket("t-template", filled, tmp_path)
    assert ticket.frontmatter.kind == kind
    assert ticket.context == ("src/thing.py",)
    assert ticket.regression == (("uv", "run", "python", "tests/reproduce.py") if kind == "bug" else ())
    assert ticket.carries == (("tests/reproduce.py",) if kind == "bug" else ())


def test_new_skeleton_is_draft_until_intake(repo):
    from clutch import __main__ as cli

    root, g, journal = repo
    assert cli.main(["ticket", "new", "aaa-wip"], cwd=root) == 0
    path = root / "tickets/aaa-wip/ticket.md"
    text = path.read_text()
    assert "state: draft\n" in text.split("---", 2)[1]
    samples = {
        "none or bullets of existing ticket stems": "none",
        "existing repo-relative read-first path": "clutch/thing.py",
        "declare boundaries or none with a reason": "none\n- reason: no behavior changes",
        "observable outcome and why it matters": "The command prints ok for operators.",
        "what changes and what stays outside this ticket": "In: the command. Out: other commands.",
        "repo-relative writable path prefix": "clutch/thing.py",
        "measurable outcome naming a check in backticks": "`uv run pytest` exits 0.",
        "argv command that exits 0": "uv run pytest",
        "outcome that rejects the branch": "The command needs a new dependency.",
        "estimated integer minutes": "10",
        "larger deadline in integer minutes": "20",
    }
    path.write_text(re.sub(r"<([^<>]+)>", lambda match: samples[match[1]], text))
    assert validate_ticket("aaa-wip", path.read_text(), root).frontmatter.state == "draft"


def test_new_bug_copies_evidence(repo, capsys):
    from clutch import __main__ as cli

    root, _, _ = repo
    (root / "failure.txt").write_bytes(b"observed failure\x00")
    assert cli.main(["ticket", "new", "t-bug", "--kind", "bug", "--evidence", "failure.txt"], cwd=root) == 0
    assert (root / "tickets/t-bug/ticket.md").read_text() == template("bug")
    assert sorted(p.relative_to(root).as_posix() for p in (root / "tickets/t-bug").rglob("*") if p.is_file()) == ["tickets/t-bug/evidence/failure.txt", "tickets/t-bug/ticket.md"]
    assert (root / "tickets/t-bug/evidence/failure.txt").read_bytes() == b"observed failure\x00"
    assert "no evidence file" not in capsys.readouterr().out


def test_new_prints_bug_evidence_finding(repo, monkeypatch, capsys):
    from clutch import __main__ as cli

    root, _, _ = repo
    (root / "failure.txt").write_text("observed failure")
    monkeypatch.setattr(cli, "template", lambda kind: complete(bug_text()))
    assert cli._new(root, "t-bug", "bug", ("failure.txt",)) == 0
    assert "no evidence file" not in capsys.readouterr().out


@pytest.mark.parametrize("case", ["missing", "directory", "symlink", "duplicate", "feature"])
def test_new_refuses_invalid_evidence(repo, capsys, case):
    from clutch import __main__ as cli

    root, _, _ = repo
    (root / "failure.txt").write_text("failure")
    (root / "other").mkdir()
    (root / "other/failure.txt").write_text("different failure")
    (root / "link.txt").symlink_to(root / "failure.txt")
    paths = {"missing": ["missing.txt"], "directory": ["other"], "symlink": ["link.txt"], "duplicate": ["failure.txt", "other/failure.txt"], "feature": ["failure.txt"]}[case]
    kind = "feature" if case == "feature" else "bug"
    assert cli.main(["ticket", "new", "t-bug", "--kind", kind, "--evidence", *paths], cwd=root) == 2
    assert not (root / "tickets/t-bug").exists()
    error = capsys.readouterr().err
    assert (paths[0] if case in {"missing", "directory", "symlink"} else "duplicate" if case == "duplicate" else "bug tickets") in error


def test_runs_before_parsing_and_refusals(repo):
    root, _, _ = repo
    write(root, "t-other", VALID)

    def hinted(target):
        return complete(VALID + f"\n## Runs before\n- {target}\n")

    assert validate_ticket("t-one", hinted("t-other"), root).runs_before == ("t-other",)
    for target in ("t-one", "missing", "none"):
        findings = refusal(root, hinted(target))
        assert all("Runs before" in f.message and f.paved_road for f in findings)
    write(root, "t-other", hinted("t-one"))
    findings = refusal(root, hinted("t-other"))
    assert "Runs before" in findings[0].message and "cycle" in findings[0].message
    assert findings[0].paved_road == "drop the edge that inverts the intended order"


def test_plan_contract_section_is_unknown(repo):
    root, _, _ = repo
    text = VALID.replace("## Goal / Why", "## Plan contract\n- section 11\n\n## Goal / Why")
    assert "unknown body section" in messages(refusal(root, text))


def test_context_section_findings(repo):
    root, _, _ = repo
    (root / "m.py").write_text("class B:\n    def run(self):\n        return 7\n")
    (root / "d.md").write_text("## Two\na\n## Two\nb\n")
    for entry in ("m.py::Missing", "m.py#Two", "d.md::B", "d.md#Nope", "d.md#Two", "m.py\n- m.py::B.run"):
        [finding] = refusal(root, VALID.replace("clutch/thing.py\n\n## Goal", entry + "\n\n## Goal"))
        assert finding.paved_road and "Context" in finding.message  # each bad entry is refused with a fix


def test_context_directory_is_refused(repo):
    root, _, _ = repo
    text = complete(VALID.replace("clutch/thing.py\n\n## Goal", "clutch\n\n## Goal"))
    with pytest.raises(TicketInvalid) as exc:
        validate_ticket("t-one", text, root)
    assert any("Context" in finding.message and "file" in finding.message for finding in exc.value.findings)


def test_context_whole_file_binary_is_refused(repo):
    root, _, _ = repo
    (root / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    [finding] = refusal(root, VALID.replace("clutch/thing.py\n\n## Goal", "image.png\n\n## Goal"))
    assert "Context" in finding.message and finding.paved_road  # binary is refused with a remedy


def test_context_binary_selector_and_fenced_heading(repo):
    root, _, _ = repo
    (root / "image.png").write_bytes(b"\xff")
    [finding] = refusal(root, VALID.replace("clutch/thing.py\n\n## Goal", "image.png#x\n\n## Goal"))
    assert ".md" in finding.message  # extension checked before decoding
    (root / "d.md").write_text("## Two\n```\n# Two\n```\ntext\n## Three\n")
    ticket = validate_ticket("t-one", complete(VALID.replace("clutch/thing.py\n\n## Goal", "d.md#Two\n\n## Goal")), root)
    from clutch.stages import implement_inputs

    assert implement_inputs(root, "", ticket, ())["context"] == "### d.md#Two\n## Two\n```\n# Two\n```\ntext\n"  # fence is not a heading


def test_context_whole_file_unchanged(repo):
    from clutch.stages import implement_inputs

    root, _, _ = repo
    (root / "clutch/thing.py").write_text("first = 1\nsecond = 2\n")
    ticket = validate_ticket("t-one", complete(VALID), root)
    assert implement_inputs(root, "", ticket, ())["context"] == "### clutch/thing.py\nfirst = 1\nsecond = 2\n"  # whole file, not an excerpt


def test_new_names_installed_authoring_guide(repo, capsys):
    import clutch
    from clutch import __main__ as cli
    from clutch.runner import Refusal

    root, _, _ = repo
    guide = Path(clutch.__file__).parent / "docs" / "host-authoring.md"
    assert cli._new(root, "new-guide") == 0
    assert f"read the ticket authoring guide before filling sections: {guide}" in capsys.readouterr().out.splitlines()
    with pytest.raises(Refusal) as error:
        cli._new(root, "new-guide")
    assert f"read {guide}, then edit it in place, or pick a new stem" in str(error.value)
