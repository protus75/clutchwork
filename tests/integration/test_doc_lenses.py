"""Verify installed lenses against their owners and run the shipped workflows."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration tests that check the installed review lenses match their owner prompt docs word for word, test `doc facets` listing and alias selection, and run the shipped review and compression workflows.
# relates: [clutch/__main__.py, clutch/docs_agent/facets.py, clutch/docs_agent/review.py, tests/unit/test_doc_lenses.py]
# owner: engine
# verified: 1b281053
# hash: 79120647d30f3ccaae17f7cd332009a5f4323bc8ee6fb105c02e2ce1b782dfe7

import json
from pathlib import Path

import pytest

from clutch.__main__ import main
from clutch.docs_agent import facets
from clutch.docs_agent.review import parse_lens_sections
from tests.unit.test_doc_lenses import ALIASES, CASES, WEB, compress, exercise

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "tag,file,heading",
    [
        ("scope", "Cut", "Cut agent"),
        ("viability", "Kill", "Kill agent"),
        ("buildability", "BuildIt", "Dry-run agent"),
        ("compression", "Compression", "Compressor"),
        ("rules", "Rule", "Rule review agent"),
    ],
)
def test_owner_roles_verbatim(tag, file, heading):
    source = f"docs/document-agent/review/{file}Review.md"
    text = (ROOT / source).read_text()
    lens = facets.load_facet("review/" + tag)
    roles, _ = parse_lens_sections(lens)
    headings = [heading, "Fidelity agent" if tag == "compression" else "Synthesis agent"]
    # A shared or truncated synthesis prompt must fail even if both roles parse.
    expected = {role: text.split(f"# {title} prompt (verbatim)\n", 1)[1].split("\n# ", 1)[0].strip() for role, title in zip(CASES[tag][0], headings, strict=True)}
    assert (lens.source, roles) == (source, expected)


def test_review_listing_and_selection(capsys):
    main(["doc", "facets", "--trigger", "review", "--dimension", "review", "--json"], cwd=ROOT)
    # Reject missing tags or aliases listed as independent lenses.
    assert sorted(json.loads(capsys.readouterr().out)["facets"]["review"]) == sorted(CASES)
    aliases = {}
    for tag in CASES:
        lens = facets.load_facet("review/" + tag)
        aliases.update({"review/" + alias: lens.key for alias in lens.aliases})
        _, schemas = parse_lens_sections(lens)
        # Reject derive leakage and roles missing output instructions.
        assert (lens.applies_to, sorted(role for role, body in schemas.items() if body)) == (["review"], sorted(CASES[tag][0]))
        if tag.startswith("web"):
            assert lens.verdicts == WEB
        for name in [tag, *lens.aliases]:
            assert facets.resolve_selection("review", {"review": name})[1] == [lens]
    assert aliases == facets.FACET_ALIASES
    with pytest.raises(facets.FacetError, match="Choose a facet"):
        facets.load_facet("review/unknown")
    with pytest.raises(facets.FacetError, match="Choose a facet"):
        facets.resolve_selection("review", {"review": "unknown"})


@pytest.mark.asyncio
@pytest.mark.parametrize("tag", [*ALIASES.values(), "web-page", "web-set"])
async def test_shipped_review(tag):
    await exercise(tag, {})


@pytest.mark.asyncio
async def test_shipped_compression():
    await compress({}, "~~~\ny\n~~~\n")
