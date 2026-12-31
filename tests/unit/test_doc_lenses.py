"""Exercise review contracts with synthetic specs and a scripted driver."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that use synthetic lens specs and a scripted driver to test review lens aliases, protected-region checks, rule budgets, and multi-stage review and compression call sequences.
# relates: [clutch/docs_agent/facets.py, clutch/docs_agent/review.py, clutch/llm.py, tests/unit/test_doc_review_runner.py]
# owner: engine
# verified: 08c7ea4c
# hash: 785284cdc561a91ed979b2c3be60df2c71dd43658cf9603a7c5ca9045fb39ea3

import json
from pathlib import Path

import pytest
import yaml

from clutch.docs_agent import facets
from clutch.docs_agent.review import DocReviewError, check_protected_regions, check_rule_budget, run_doc_review
from clutch.llm import IsolatedInput
from tests.unit.test_doc_review_runner import driver_for, specs

ALIASES = {"cut": "scope", "kill": "viability", "build-it": "buildability", "ai-rules": "rules"}
SPECIALISTS = ["web_ia_consistency", "web_editorial_graphics", "web_responsive_ux", "web_seo_protection"]
WEB = ["REVISE", "APPROVE WITH MINOR POLISH", "APPROVE"]
CASES = {
    "scope": (["cut", "synthesis"], {}, "TRIMMABLE"),
    "viability": (["kill", "synthesis"], {}, "VIABLE"),
    "buildability": (["dry_run", "synthesis"], {"PHASE_SCOPE": "required"}, "GAPS-FIXABLE"),
    "automatable": (["dry_run_author", "synthesis"], {"PHASE_SCOPE": "required"}, "AUTOMATABLE"),
    "rules": (["rule_review", "synthesis"], {"PEER_PATHS": "optional"}, "LEAN"),
    "compression": (["compressor", "fidelity"], {"SPEC_PATH": "generated"}, "LOSSY"),
    "web-page": (["page_review"], {}, "REVISE"),
    "web-set": ([*SPECIALISTS, "synthesis"], {}, "REVISE"),
}
DOC = "intro\n~~~\nx\n~~~\n"
BASE = dict(code="contrast", message="dim", paved_road="brighten", location="L4")


@pytest.fixture
def synthetic(specs):
    doc = specs["doc_specs_dir"]
    for tag, (roles, params, vote) in CASES.items():
        stages = []
        body = ""
        for i, role in enumerate(roles):
            sees = ["document"]
            if role in ("synthesis", "fidelity"):
                sees.extend(f"stage.{j}" for j in range(i))
            stages.append(dict(role=role, count=3 if not i and tag in ALIASES.values() else 1, isolated=True, sees=sees))
            body += f"## Role: {role}\nReview <FILE> for <PHASE_SCOPE> at <PEER_PATHS>, <subdir>/AGENTS.md <SPEC_PATH>\n## Schema: {role}\nCheck\n"
        key = "review/" + tag
        header = dict(
            facet=key,
            version="1.0",
            summary=tag,
            aliases=[a for a, t in ALIASES.items() if t == tag],
            applies_to=["review"],
            stages=stages,
            params={"FILE": "document", **params},
            verdicts=WEB if tag.startswith("web") else [vote],
        )
        path = doc / facets.FACETS[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("---\n" + yaml.safe_dump(header) + "---\n" + body)
    return dict(specs_dir=specs["specs_dir"], doc_specs_dir=doc)


def test_aliases(synthetic):
    # Catch missing aliases and extra canonical rows.
    assert (facets.FACET_ALIASES, sorted(k for k in facets.FACETS if k.startswith("review/"))) == ({f"review/{a}": f"review/{t}" for a, t in ALIASES.items()}, sorted("review/" + tag for tag in CASES))
    for alias, tag in ALIASES.items():
        lens = facets.load_facet("review/" + alias, specs_dir=synthetic["doc_specs_dir"])
        assert (lens.tag, lens.aliases) == (tag, [alias])


@pytest.mark.parametrize("edges", [("~~~py", "~~~"), ("````sh", "````"), ("BEGIN_TABLE", "END_TABLE"), ("<!-- clutch:core begin -->", "<!-- clutch:core end -->")])
def test_protected_blocks(edges):
    block = f"{edges[0]}\r\nx\r\n{edges[1]}\r\n"
    # Comparing whole documents would reject a moved intact block.
    assert check_protected_regions("intro\n" + block, block) == []
    # A set loses the second copy. Normalization masks newline edits.
    for draft in ("", block.replace("x", "y"), block.replace("\r\n", "\n"), block):
        original = "intro\n" + block if draft != block else block * 2
        errors = check_protected_regions(original, draft)
        assert [(e.code, e.line, ("4-6" if draft == block else "2-4") in e.message) for e in errors] == [("verbatim_violation", 4 if draft == block else 2, True)]


def test_rule_budget():
    text = "<!-- clutch:meta\nkind: rule\npurpose: Help: rules\nowner: team\nrelates: [a]\n-->\nBEGIN_X\nx\nEND_X\n"
    facts = check_rule_budget("a", text, peers={"b": "z\n" * 200, "c": "é" * 4096, "d": "z\n" * 198 + "z" * 7795})
    # Character counts, strict > and measuring the primary for every peer all differ.
    assert {k: (v["lines"], v["bytes"], v["over_line_budget"], v["over_byte_budget"]) for k, v in facts.items()} == {
        "a": (9, len(text), False, False),
        "b": (200, 400, True, False),
        "c": (1, 8192, False, True),
        "d": (199, 8191, False, False),
    }
    # Empty annotation and off-by-one spans miss evidence.
    assert (facts["a"]["meta"], facts["a"]["markers"]) == ({"kind": "rule", "purpose": "Help: rules", "owner": "team", "relates": ["a"]}, [(7, 9)])


def files(request):
    return {item.rel_path: item.content for item in request.isolated_inputs}


async def exercise(tag, options):
    roles, _, vote = CASES[tag]
    lens = next((a for a, t in ALIASES.items() if t == tag), tag)
    params = {}
    if tag == "buildability":
        with pytest.raises(DocReviewError, match="PHASE_SCOPE"):
            await run_doc_review(None, lens, "plan.md", DOC, **options)
        params["PHASE_SCOPE"] = "Milestone XYZ"
    image = IsolatedInput("render.png", b"pixels")
    renders = [IsolatedInput(image.rel_path, image.content, "render_artifact", image.digest)] if tag.startswith("web") else []
    multi = tag == "web-set"
    n = 4 if multi else 3 if tag in ALIASES.values() else 1
    replies = [dict(summary="read", verdict=vote, findings=[dict(BASE, id="a", scope="page", path=f"{i}.html", root_path="layout")]) for i in range(n)]
    ids = [f"s{i}:m0:a" if multi else f"m{i}:a" for i in range(n)]
    if n > 1:
        final = dict(summary="verified", verdict=vote, clusters=[dict(BASE, finding_ids=ids)])
        if multi:
            replies.append(dict(final, clusters=[]))
        replies.append(final)
    driver = driver_for(Path("/state"), list(map(json.dumps, replies)))
    report = await run_doc_review(driver, lens, "plan.md", DOC, params=params, render_artifacts=renders, **options)
    calls = driver.llm.requests
    # Extra synthesis, lost renders or leaking earlier specialists change the call sequence.
    inputs = {"plan.md": DOC.encode(), **{r.rel_path: r.content for r in renders}}
    if tag == "rules":
        inputs["mechanical-precheck.json"] = json.dumps(check_rule_budget("plan.md", DOC)).encode()
        # Omitted optional params must resolve without consuming literal placeholders.
        assert ("at none," in calls[0].rendered, "<subdir>/AGENTS.md" in calls[0].rendered, files(calls[-1])["mechanical-precheck.json"]) == (True, True, inputs["mechanical-precheck.json"])
    if tag == "buildability":
        assert "Milestone XYZ" in calls[0].rendered
    assert (report.lens, [s.role for s in report.stages], [(r.isolated, files(r)) for r in calls[:n]], len(calls)) == (tag, roles, [(True, inputs)] * n, n + int(n > 1) + int(multi))
    if n == 1:
        return
    staged = files(calls[-1])
    paths = [f"stage-{i}/member-0.json" if multi else f"stage-0/member-{i}.json" for i in range(n)]
    union = "panel-union.json" if multi else "stage-0/panel-union.json"
    # Catch per-stage unions or local-only member ids.
    assert (list(staged), [json.loads(staged[p])["findings"][0]["id"] for p in paths]) == ([*inputs, *paths, union], ids)
    if multi:
        [item] = json.loads(staged[union])["merged"]
        # Taking only the last panel loses shared-root attribution and omitted-id retry.
        assert (item["finding"]["scope"], item["finding"]["affected_count"], item["members"], "doc_accounting" in calls[-1].rendered) == ("systemic", 4, [0, 1, 2, 3], True)


@pytest.mark.asyncio
@pytest.mark.parametrize("tag", [*ALIASES.values(), "web-page", "web-set"])
async def test_synthetic_review(synthetic, tag):
    await exercise(tag, synthetic)


async def compress(options, draft):
    ledger = dict(
        judgment_ledger=[{"quote": "x"}],
        flagged_ambiguities=["x"],
        duplicate_map=[{"from": "here"}],
        divergent_duplicates=[{"a": "b"}],
        obligation_suggestions=[{"keyword": "MAY"}],
        metrics={"ratio": 1},
    )
    first = dict(summary="private", draft_text=draft, **ledger)
    final = dict(summary="checked", verdict="LOSSY", findings=[dict(BASE, id="issue")])
    driver = driver_for(Path("/state"), list(map(json.dumps, [first, dict(final, verdict="unknown"), dict(final, findings=[dict(BASE, id="issue", location="L7")]), final])))
    report = await run_doc_review(driver, "compression", "plan.md", DOC, **options)
    start, _, bad, repair = driver.llm.requests
    staged = files(repair)
    # Catch summary leakage, missing ledgers and comparing draft to itself.
    assert ("draft-spec.md" in start.rendered, staged["draft-spec.md"], json.loads(staged["stage-0/compressor-ledger.json"]), json.loads(staged["stage-0/protected-regions-diff.json"])) == (
        True,
        draft.encode(),
        ledger,
        [f.model_dump() for f in check_protected_regions(DOC, draft)],
    )
    # Draft-only location validation loses L4 on short drafts. A synthesis gate rejects this independent audit.
    assert ("doc_verdict" in bad.rendered, "doc_location" in repair.rendered, report.draft_text, [f.code for f in report.mechanical_findings], report.findings[0].id) == (
        True,
        True,
        draft,
        [] if draft == DOC else ["verbatim_violation"],
        "issue",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("draft", [DOC, "~~~\ny\n~~~\n"])
async def test_synthetic_compression(synthetic, draft):
    await compress(synthetic, draft)
