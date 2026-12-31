"""Manifest boundaries, file drift and config-free document discovery."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for clutch.docset/1.0 manifests: markdown section hashing, strict round-trip validation, derived-doc and render-artifact drift states, derive guard, stratified sampling, and local/workspace docset discovery through `clutch doc status`.
# relates: [clutch/__main__.py, clutch/docs_agent/docset.py]
# owner: engine
# verified: ae357fce
# hash: 2c89b7f2c55b6a38cd5229e8c04c508c97125bcffe319f77614150247cba2a73

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from clutch.__main__ import main
from clutch.docs_agent.docset import (
    DocsetError,
    discover_docsets,
    docset_status,
    dump_docset,
    ensure_can_derive,
    hash_markdown_sections,
    load_docset,
    parse_docset,
    select_stratified_sample,
    slugify_heading,
    write_docset,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def test_sections():
    assert slugify_heading(" --A! B--- C_d-- ") == "a-b-c_d"
    assert slugify_heading("***") == "section"
    blocks = ["# A\n```md\n# hidden\n```\n", "## A ##\n~~~\n# hidden too\n~~~\n", "# A-2\n", "###### A\nend"]
    text = "intro\n" + "".join(blocks)
    assert hash_markdown_sections(text.replace("\n", "\r\n")) == {key: digest(block.encode()) for key, block in zip(["a", "a-2", "a-2-2", "a-3"], blocks, strict=True)}
    assert hash_markdown_sections("plain\n####### too deep") == {}


@pytest.fixture
def manifest():
    return {
        "schema": "clutch.docset/1.0",
        "canonical": {"path": "plan.md", "facets": {"type": "plan"}, "sections": {"intro": digest(b"before")}},
        "derived": [
            {
                "path": "short.md",
                "facets": {"audience": "user"},
                "hash": digest(b"short"),
                "renders": [{"path": "short.html", "format": "html", "theme": "dark"}],
                "built_from": {"commit": "abc", "sections": {"intro": digest(b"# Intro\n")}},
                "fidelity": {"verdict": "LOSSLESS", "report": "review.md"},
            }
        ],
        "render_producer": {"argv": ["build"], "outputs": ["shot.png"]},
        "render_artifacts": [{"path": "shot.png", "kind": "screenshot", "sha256": "sha256:" + digest(b"image"), "viewport": "mobile", "theme": "light", "url": "/"}],
        "scopes": {"mechanical_scope": ["*.html"], "model_scope": {"full": ["hub.html"], "sample": [{"family": "games", "population_count": 3, "max_count": 2, "selected": ["a", "b"]}]}},
    }


def test_round_trip(tmp_path, manifest):
    path = tmp_path / "new/docset.yaml"
    write_docset(path, manifest)
    assert yaml.safe_load(dump_docset(load_docset(path))) == manifest


def test_forward_read_only(manifest):
    manifest.update(schema="clutch.docset/1.1", future=True)
    manifest["derived"][0]["built_from"]["future"] = 1
    parsed = parse_docset(yaml.safe_dump(manifest))
    assert parsed.schema == "clutch.docset/1.1"
    with pytest.raises(DocsetError, match="1.0"):
        dump_docset(parsed)


@pytest.mark.parametrize("text", ["[", "canonical: {path: a, facets: {}}", "schema: clutch.docset/2.0\ncanonical: {path: a, facets: {}}"])
def test_invalid_read(text):
    with pytest.raises(DocsetError, match="clutch.docset/1.0"):
        parse_docset(text)


@pytest.mark.parametrize("path", ["", "../a", "/a", "a\\b", "a\0b"])
def test_unsafe(manifest, path):
    manifest["canonical"]["path"] = path
    with pytest.raises(DocsetError, match="safe relative path"):
        dump_docset(manifest)


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(extra=1),
        lambda m: m["canonical"].update(extra=1),
        lambda m: m["canonical"].update(facets={"type": "html"}),
        lambda m: m["canonical"].update(facets={"other": "plan"}),
        lambda m: m["derived"][0]["renders"][0].update(format="markdown"),
        lambda m: m["derived"][0]["renders"][0].update(format="text", theme=None),
        lambda m: m["derived"][0].update(path="plan.md"),
        lambda m: m["derived"].extend(m["derived"]),
        lambda m: m["render_artifacts"].extend(m["render_artifacts"]),
        lambda m: m["render_artifacts"][0].update(sha256=digest(b"image")),
        lambda m: m["scopes"]["model_scope"]["sample"][0].update(max_count=1),
        lambda m: m["scopes"]["model_scope"]["sample"][0].update(population_count=1),
        lambda m: m["scopes"]["model_scope"]["sample"][0].update(selected=["a", "a"]),
    ],
)
def test_strict(manifest, change):
    change(manifest)
    with pytest.raises(DocsetError):
        dump_docset(manifest)


def test_status(tmp_path, manifest):
    path = tmp_path / "docset.yaml"
    (tmp_path / "plan.md").write_bytes(b"# Intro\n# Changed\n")
    doc = manifest["derived"][0]
    manifest["derived"] = []
    expected = []
    for name, state in zip("abcde", ["current", "stale", "diverged", "stale+diverged", "missing"], strict=True):
        sections = doc["built_from"]["sections"].copy()
        if name in "bd":
            sections.update(removed=digest(b"gone"), changed=digest(b"old"))
        if name != "e":
            (tmp_path / name).write_bytes(b"short" if name in "ab" else b"edited")
        manifest["derived"].append({**doc, "path": name, "built_from": {"sections": sections}})
        expected.append({"path": name, "state": state, "facets": doc["facets"], "fidelity": doc["fidelity"], "stale_sections": ["changed", "removed"] if name in "bd" else []})
    shot = manifest["render_artifacts"][0]
    manifest["render_artifacts"].extend([{**shot, "path": "old"}, {**shot, "path": "gone"}])
    (tmp_path / "shot.png").write_bytes(b"image")
    (tmp_path / "old").write_bytes(b"edited")
    write_docset(path, manifest)
    report = docset_status(path, scope="demo")
    assert report == {
        "scope": "demo",
        "docset_dir": str(tmp_path),
        "manifest_path": str(path),
        "canonical": {"path": "plan.md", "facets": {"type": "plan"}, "section_count": 2},
        "derived": expected,
        "scopes": manifest["scopes"],
        "render_artifacts": [{**item, "state": state} for item, state in zip(manifest["render_artifacts"], ["current", "drifted", "missing"], strict=True)],
    }


@pytest.mark.parametrize("state", ["diverged", "stale+diverged"])
def test_guard(state):
    row = {"state": state, "path": "notes.md"}
    with pytest.raises(DocsetError, match="clutch doc fold notes.md.*--discard-edits"):
        ensure_can_derive(row)
    ensure_can_derive(row, discard_edits=True)
    ensure_can_derive({"state": "stale", "path": "notes.md"})


def test_missing(tmp_path, manifest):
    path = tmp_path / "docset.yaml"
    write_docset(path, manifest)
    with pytest.raises(DocsetError, match="plan.md"):
        docset_status(path)
    (tmp_path / "plan.md").write_text("# Plan")
    (tmp_path / "short.md").mkdir()
    with pytest.raises(DocsetError, match="short.md"):
        docset_status(path)


def test_sampling():
    candidates = list("gfedcbaa")
    density = dict(a=2, b=4, c=1, d=4, e=3, f=0, g=2)
    assert select_stratified_sample(candidates, max_count=3, density=density) == ["b", "f", "g"]
    assert select_stratified_sample(candidates, max_count=1, density=density) == ["b"]
    assert select_stratified_sample(candidates, max_count=5) == list("agdcf")
    assert select_stratified_sample(["b", "a", "a"], max_count=2) == ["a", "b"]
    with pytest.raises(DocsetError, match="max_count"):
        select_stratified_sample(candidates, max_count=0)


def make_set(root):
    path = root / "docs/sub/docset.yaml"
    write_docset(path, {"schema": "clutch.docset/1.0", "canonical": {"path": "source.md", "facets": {}}})
    path.with_name("source.md").write_text("# Heading")
    return path


def test_local(tmp_path, capsys):
    assert main(["doc", "status"], cwd=tmp_path, env={}) == 0
    assert capsys.readouterr().out == "doc status: none\n"
    local = make_set(tmp_path)
    other = make_set(tmp_path / "other")
    assert discover_docsets(cwd=tmp_path) == [(None, local)]
    assert discover_docsets(cwd=tmp_path, paths=[other]) == [(None, other)]
    assert discover_docsets(cwd=tmp_path, paths=[other.parent, Path("other")]) == [(None, other)]
    assert main(["doc", "status", "other"], cwd=tmp_path, env={}) == 0
    assert capsys.readouterr().out == f"{other.parent}/source.md\n"
    with pytest.raises(DocsetError, match="absent"):
        discover_docsets(cwd=tmp_path, paths=[Path("absent")])


def test_workspace(tmp_path, capsys):
    ws = tmp_path / "ws"
    shared = make_set(ws)
    alpha = make_set(tmp_path / "alpha")
    beta = make_set(tmp_path / "beta")
    make_set(tmp_path / "offline")
    projects = [{"slug": name, "root_path": str(tmp_path / name), "active": name != "offline"} for name in ("beta", "offline", "alpha")]
    (ws / "workspace.yaml").write_text(yaml.safe_dump({"projects": projects}))
    assert discover_docsets(cwd=tmp_path, workspace_dir=ws) == [("alpha", alpha), ("beta", beta), ("workspace", shared)]
    assert main(["doc", "status", "--project", "beta", "--json"], cwd=tmp_path, env={"CLUTCH_WORKSPACE": "ws"}) == 0
    assert [(row["scope"], row["manifest_path"]) for row in json.loads(capsys.readouterr().out)["docsets"]] == [("beta", str(beta))]
    assert main(["doc", "status", "--workspace", "ws", "--project", "offline"], cwd=tmp_path, env={}) == 2
    assert "alpha, beta" in capsys.readouterr().err


@pytest.mark.parametrize(("args", "message"), [([], "clutch.docset/1.0"), (["--workspace", "absent"], "workspace.yaml"), (["--project", "unknown"], "--workspace")])
def test_refused(tmp_path, capsys, args, message):
    if not args:
        make_set(tmp_path).write_text("[")
    assert main(["doc", "status", *args], cwd=tmp_path, env={}) == 2
    assert message in capsys.readouterr().err
