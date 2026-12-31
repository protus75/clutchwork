"""Document rendering with synthetic styles and a recording PDF converter."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit-tests document rendering with synthetic themes and a recording PDF converter: workspace documents config validation, theme lookup and safety, Markdown-to-HTML output, byte-exact Markdown copies, PDF conversion, and `doc render` CLI errors and outputs.
# relates: [clutch/__main__.py, clutch/docs_agent/render.py, clutch/seams.py, clutch/workspace.py]
# owner: engine
# verified: 150a517e
# hash: 3fddb732f54117105120c4f91b3445b20cc5d8d1b64fece001f3c9e7cbc665ca

import asyncio
import json
from pathlib import Path

import pytest

from clutch.__main__ import main
from clutch.docs_agent import render as r
from clutch.seams import ExecutableNotFound
from clutch.workspace import DocumentsConfig, WorkspaceError, load_workspace


def test_workspace(tmp_path):
    path = tmp_path / "workspace.yaml"
    path.write_text("projects: []")
    defaults = load_workspace(tmp_path).documents.model_dump()
    settings = {"facets_dir": "custom", "review": {"panel": 2, "diverse": True}, "render": {"pdf": ["print", "--quiet"]}}
    path.write_text(json.dumps({"documents": settings}))
    # Catch lost settings and changed defaults independently.
    assert (defaults, load_workspace(tmp_path).documents.model_dump()) == ({"facets_dir": None, "review": {"panel": 3, "diverse": False}, "render": {"pdf": None}}, settings)


@pytest.mark.parametrize(
    "settings",
    [
        {"extra": 1},
        {"review": {"extra": 1}},
        {"render": {"extra": 1}},
        {"review": {"panel": 1}},
        {"review": {"panel": True}},
        {"facets_dir": "  "},
        {"facets_dir": "a\0b"},
        *[{"render": {"pdf": value}} for value in [[], "tool", ["  "], ["tool", "a\0b"], ["tool", 2]]],
    ],
)
def test_invalid_workspace(tmp_path, settings):
    (tmp_path / "workspace.yaml").write_text(json.dumps({"documents": settings}))
    with pytest.raises(WorkspaceError, match="documents"):
        load_workspace(tmp_path)


@pytest.fixture
def themes(tmp_path, monkeypatch):
    folder = tmp_path / "themes"
    folder.mkdir()
    for name in ("light", "dark"):
        (folder / f"{name}.css").write_text(f"/* builtin {name} */")
    monkeypatch.setattr(r, "DEFAULT_THEMES_DIR", folder)
    return folder


def test_theme_order(themes, tmp_path):
    folder = tmp_path / "theme"
    folder.mkdir()
    for name in ("dark", "brand"):
        (folder / f"{name}.css").write_text("host " + name)
    # Builtin first loses the override, host only loses light.
    assert [r.load_theme_css(name, facets_dir=tmp_path) for name in ("light", "dark", "brand")] == ["/* builtin light */", "host dark", "host brand"]


@pytest.mark.parametrize("name", ["", "../light", "a/b", "a\\b", "bad\0", "Unknown", "absent"])
def test_invalid_theme(themes, name):
    # A file alone cannot register a builtin or authorize traversal.
    if name in ("Unknown", "absent"):
        (themes / f"{name}.css").write_text("unregistered")
    with pytest.raises(r.RenderError, match=("Invalid theme name" if name != "absent" else "dark, light.*documents.facets_dir")):
        r.load_theme_css(name)


def test_escape(themes, tmp_path):
    (tmp_path / "theme").mkdir()
    (tmp_path / "theme/light.css").symlink_to(themes / "dark.css")
    with pytest.raises(r.RenderError, match="documents.facets_dir"):
        r.load_theme_css("light", facets_dir=tmp_path)


def test_injection(themes):
    (themes / "dark.css").write_text("</StYle><script>")
    with pytest.raises(r.RenderError, match="style"):
        r.load_theme_css("dark")


def test_missing_theme(tmp_path):
    with pytest.raises(r.RenderError, match="documents.facets_dir"):
        r.load_theme_css("dark", themes_dir=tmp_path, facets_dir=tmp_path)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "# Go -- now!\n## Go now\n###### Go now\n[again](#go-now-2)",
            '<h1 id="go-now">Go -- now!</h1>\n<h2 id="go-now-2">Go now</h2>\n<h6 id="go-now-3">Go now</h6>\n<p><a href="#go-now-2">again</a></p>',
        ),
        ("| A | B |\n|---|:---:|\n| *one* | **two** |", "<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td><em>one</em></td><td><strong>two</strong></td></tr></tbody></table>"),
        (
            "see[^A!] and [^missing]\n\n[^A!]: *first*\n    next",
            '<p>see<sup id="fnref-a"><a href="#fn-a">1</a></sup> and [^missing]</p>\n<section class="footnotes"><ol><li id="fn-a"><em>first</em> next <a href="#fnref-a" class="footnote-backref">↩</a></li></ol></section>',
        ),
        ("- top\n  1. middle\n     + inner\n  2. next\n* end\n1. other", "<ul><li>top<ol><li>middle<ul><li>inner</li></ul></li><li>next</li></ol></li><li>end</li></ul>\n<ol><li>other</li></ol>"),
        ("> quote\n> again\n---\n***\n___", "<blockquote><p>quote\nagain</p></blockquote>\n<hr>\n<hr>\n<hr>"),
        (
            "<script>& `*<x>*` [local](../a) [web](https://a/?x&y) ![A&](p.png)",
            '<p>&lt;script&gt;&amp; <code>*&lt;x&gt;*</code> <a href="../a">local</a> <a href="https://a/?x&amp;y">web</a> <img src="p.png" alt="A&amp;"></p>',
        ),
        ("[stop](JaVaScRiPt:alert(1)) ![bad](javascript:x)", "<p>stop bad</p>"),
        (
            "```mermaid\n# X\nA --> B & <C>\n```\n~~~\n**raw**\n~~~\n# X",
            '<pre><code class="language-mermaid"># X\nA --&gt; B &amp; &lt;C&gt;</code></pre>\n<pre><code>**raw**</code></pre>\n<h1 id="x">X</h1>',
        ),
    ],
    ids=["anchors", "cells", "backlink", "nesting", "quote", "escaping", "unsafe", "fences"],
)
def test_blocks(source, expected):
    # Each exact fragment rejects missing markup, extra interpretation or reordered text.
    assert r.markdown_to_html(source) == expected


def test_slug():
    assert [r.slugify_heading(x) for x in (" -Foo_bar?! -- A- ", "!")] == ["foo_bar-a", "section"]


def test_titles(themes):
    # A regex over raw lines would select the fenced heading.
    assert [r.render_html(text, title=title).split("<title>")[1].split("</title>")[0] for text, title in [("~~~\n# fake\n~~~\n## A&B\n# last", None), ("# ignored", "<custom>"), ("plain", None)]] == [
        "A&amp;B",
        "&lt;custom&gt;",
        "Document",
    ]


RAW = "café\r\nnext".encode()


@pytest.fixture
def source(tmp_path, themes):
    path = tmp_path / "plan.md"
    path.write_bytes(RAW)
    return path


def test_markdown(source, tmp_path):
    out = tmp_path / "nested" / "copy.md"
    result = asyncio.run(r.render_document(source, fmt="markdown", output_path=out))
    # Detect newline translation and counting characters instead of bytes.
    assert (out.read_bytes(), result) == (RAW, dict(format="markdown", theme=None, input=str(source), output=str(out), bytes=len(RAW)))


def test_bad_encoding(source):
    source.write_bytes(b"\xff")
    with pytest.raises(r.RenderError, match="UTF-8"):
        asyncio.run(r.render_document(source, fmt="markdown"))


class Printer:
    def __init__(self, mode="success", lock=None):
        self.mode = mode
        self.lock = lock

    async def run(self, argv, *, cwd, env, timeout):
        temp = Path(argv[1].removeprefix("--in="))
        out = Path(argv[2].removeprefix("--out="))
        self.temp = temp
        self.call = (argv, cwd, env, timeout, self.lock.locked() if self.lock else None, temp.read_text())
        if isinstance(self.mode, Exception):
            raise self.mode
        if self.mode != "missing":
            out.write_bytes(b"" if self.mode == "empty" else b"%PDF-test")
        return (9 if self.mode == "error" else 0), "", "conversion failed"


def test_pdf(source, tmp_path):
    lock = asyncio.Lock()
    printer = Printer(lock=lock)
    out = tmp_path / "new" / "out.pdf"
    config = DocumentsConfig(render={"pdf": ["print", "--in={input}", "--out={output}"]})
    result = asyncio.run(r.render_document(source, fmt="pdf", output_path=out, theme="dark", documents=config, exec_=printer, cwd=tmp_path, env={"CUSTOM": "1"}, timeout=7, host_command_lock=lock))
    temp = printer.temp
    # Catch ignored lock, wrong scratch directory, argv append, lost theme and leaks.
    assert (printer.call, temp.parent, temp.suffix, temp.exists(), result) == (
        (["print", f"--in={temp}", f"--out={out}"], tmp_path, {"CUSTOM": "1"}, 7, True, r.render_html(RAW.decode(), theme="dark")),
        out.parent,
        ".html",
        False,
        dict(format="pdf", theme="dark", input=str(source), output=str(out), bytes=9),
    )


@pytest.mark.parametrize("mode", ["error", "empty", "missing", "stale", ExecutableNotFound("print"), TimeoutError(), OSError("failed")])
def test_failed_pdf(mode, tmp_path, themes):
    out = tmp_path / "out.pdf"
    if mode == "stale":
        out.write_bytes(b"old")
        mode = "missing"
    printer = Printer(mode)
    with pytest.raises(r.RenderError, match="documents.render.pdf"):
        asyncio.run(r.render_pdf("text", output_path=out, pdf_argv=["print"], exec_=printer, cwd=tmp_path, env={}))
    assert not printer.temp.exists(), "failed conversion leaked HTML"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--format", "pdf"], "documents.render.pdf"),
        (["--format", "docx"], "markdown"),
        (["--format", "markdown", "--theme", "light"], "html or pdf"),
        (["--theme", "missing"], "documents.facets_dir"),
        (["--workspace", "bad"], "workspace.yaml"),
        (["--out", "plan.md"], "different"),
        (["--out", "plan.md/file"], "writable"),
        (["missing.md"], "UTF-8"),
    ],
)
def test_cli_errors(source, tmp_path, capsys, options, message):
    args = options if options == ["missing.md"] else ["plan.md", *options]
    code = main(["doc", "render", *args], cwd=tmp_path, env={})
    assert code == 2 and message in capsys.readouterr().err, "expected refusal with recovery guidance"


def test_cli_markdown(source, tmp_path, capsys):
    code = main(["doc", "render", "plan.md", "--format", "markdown"], cwd=tmp_path, env={})
    assert (code, capsys.readouterr().out) == (0, RAW.decode()), "stdout added or translated a newline"


def test_cli_copy(source, tmp_path, capsys):
    code = main(["doc", "render", "plan.md", "--format", "markdown", "--out", "copy.md"], cwd=tmp_path, env={})
    copy = tmp_path / "copy.md"
    assert (code, copy.read_bytes(), capsys.readouterr().out) == (0, RAW, f"doc render: {copy}\n"), "ignored Markdown --out or changed bytes"


def test_inline_styles(themes):
    html = r.render_html("# Heading", theme="dark")
    assert "<style>/* builtin dark */" in html and r.SHARED_STYLESHEET in html and "<link" not in html and "<script" not in html, "missing or external assets"


def test_cli_default(source, tmp_path, capsys):
    code = main(["doc", "render", "plan.md", "--json"], cwd=tmp_path, env={"CLUTCH_WORKSPACE": "missing"})
    out = source.with_suffix(".html")
    html = out.read_bytes()
    assert (code, json.loads(capsys.readouterr().out), b"builtin light" in html) == (0, dict(format="html", theme="light", input=str(source), output=str(out), bytes=len(html)), True)


def test_cli_workspace(source, tmp_path, capsys):
    folder = tmp_path / "ws" / "brand" / "theme"
    folder.mkdir(parents=True)
    (folder / "dark.css").write_text("/* custom */")
    (tmp_path / "ws/workspace.yaml").write_text("documents: {facets_dir: brand, render: {pdf: [printer]}}")
    code = main(["doc", "render", "plan.md", "--workspace", "ws", "--theme", "dark", "--out", "custom.html"], cwd=tmp_path, env={})
    out = tmp_path / "custom.html"
    assert (code, capsys.readouterr().out, "/* custom */" in out.read_text()) == (0, f"doc render: {out}\n", True), "ignored explicit theme, workspace or destination"
    printer = Printer()
    code = main(["doc", "render", "plan.md", "--format", "pdf"], cwd=tmp_path, env={"CLUTCH_WORKSPACE": "ws"}, exec_=printer)
    assert (code, printer.call[0]) == (0, ["printer", str(printer.temp), str(source.with_suffix(".pdf"))]), "lost environment workspace or positional PDF arguments"
