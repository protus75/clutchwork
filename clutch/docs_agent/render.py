"""Render UTF-8 Markdown with embedded themes and optional host PDF conversion."""

import os
import re
from collections.abc import Mapping
from contextlib import nullcontext
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from clutch.docs_agent.docset import slugify_heading
from clutch.docs_agent.facets import FACET_TAGS
from clutch.seams import ExecutableNotFound, ProcessExec, SubprocessExec
from clutch.workspace import DocumentsConfig, atomic_write

DEFAULT_THEMES_DIR = Path(__file__).resolve().parent.parent / "specs" / "doc" / "themes"
DEFAULT_THEME = "light"
SHARED_STYLESHEET = """
body { background: var(--doc-page); color: var(--doc-text); font: 1rem/1.6 system-ui, sans-serif; }
main { max-width: 76ch; margin: auto; padding: 2rem; overflow-wrap: anywhere; }
h1,h2,h3,h4,h5,h6 { line-height: 1.2; margin-top: 1.6em; }
a { color: var(--doc-link); text-decoration: underline; }
pre,code,th { background: var(--doc-secondary-surface); }
pre { padding: 1em; overflow: auto; }
table { border-collapse: collapse; }
th,td { padding: .4em .8em; border: 1px solid var(--doc-border); }
blockquote { border-left: .25em solid var(--doc-border); padding-left: 1em; }
hr,.footnotes { border: 0; border-top: 1px solid var(--doc-border); }
.footnotes { font-size: .9em; }
img { max-width: 100%; }
"""


class RenderError(ValueError):
    pass


def load_theme_css(theme: str, *, themes_dir: Path | None = None, facets_dir: Path | None = None) -> str:
    choices = FACET_TAGS["theme"]
    message = f"Cannot load theme {theme!r}. Choose {', '.join(choices)} or add a theme under documents.facets_dir/theme/."
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", theme):
        raise RenderError(f"Invalid theme name. {message}")
    name = theme + ".css"
    path = None
    try:
        if facets_dir:
            root = (facets_dir / "theme").resolve()
            candidate = (root / name).resolve()
            if not candidate.is_relative_to(root):
                raise RenderError(message)
            if candidate.exists():
                path = candidate
        if path is None:
            if theme not in choices:
                raise RenderError(message)
            path = (themes_dir or DEFAULT_THEMES_DIR) / name
        css = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError, RuntimeError) as exc:
        raise RenderError(f"{message} {exc}") from exc
    if "</style" in css.lower():
        raise RenderError(f"Remove </style from {path}")
    return css


_INLINE = re.compile(r"`([^`]+)`|(!?)\[([^\]]*)\]\(([^()\n]*(?:\([^()\n]*\)[^()\n]*)?)\)|\[\^([^\]]+)\]|\*\*(.+?)\*\*|\*([^*]+)\*")
_HEADING = re.compile(r" {0,3}(#{1,6})\s+(.+?)\s*#*$")
_LIST = re.compile(r"( *)([-+*]|\d+\.)\s+(.+)")
_RULE = re.compile(r" {0,3}(?:-{3,}|\*{3,}|_{3,})\s*$")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})\s*(\S*)")


def _cells(line):
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def _unique(text, used):
    base = slug = slugify_heading(text)
    number = 2
    while slug in used:
        slug = f"{base}-{number}"
        number += 1
    used.add(slug)
    return slug


class _Markdown:
    def __init__(self):
        self.title = None
        self.ids = set()
        self.notes = {}

    def inline(self, text):
        parts = []
        start = 0
        for match in _INLINE.finditer(text):
            parts.append(escape(text[start : match.start()]))
            code, image, label, url, note, strong, emphasis = match.groups()
            if code is not None:
                part = f"<code>{escape(code)}</code>"
            elif url is not None:
                part = escape(label) if image else self.inline(label)
                target = url.strip()
                if not re.match(r"^[^/?#]*:", target) or target.lower().startswith(("http:", "https:")):
                    part = f'<img src="{escape(target)}" alt="{part}">' if image else f'<a href="{escape(target)}">{part}</a>'
            elif note is not None:
                if note in self.notes:
                    number, slug, _ = self.notes[note]
                    part = f'<sup id="fnref-{slug}"><a href="#fn-{slug}">{number}</a></sup>'
                else:
                    part = escape(match[0])
            elif strong:
                part = f"<strong>{self.inline(strong)}</strong>"
            else:
                part = f"<em>{self.inline(emphasis)}</em>"
            parts.append(part)
            start = match.end()
        return "".join(parts) + escape(text[start:])

    def collect(self, lines):
        """Extract definitions before expanding forward references, skipping code."""
        body = []
        used = set()
        it = iter(enumerate(lines))
        for i, line in it:
            if fence := _FENCE.match(line):
                code = []
                for _, literal in it:
                    if re.fullmatch(r" {0,3}" + fence[1] + fence[1][0] + r"*\s*", literal):
                        break
                    code.append(literal)
                attr = f' class="language-{escape(fence[2])}"' if fence[2] else ""
                body.append((attr, escape("\n".join(code))))
            elif note := re.match(r"\[\^([^\]]+)\]:\s*(.*)", line):
                content = [note[2]]
                while i + 1 < len(lines) and lines[i + 1].startswith(("  ", "\t")):
                    i, continuation = next(it)
                    content.append(continuation.strip())
                self.notes[note[1]] = len(self.notes) + 1, _unique(note[1], used), " ".join(content)
            else:
                body.append(line)
        return body

    def listing(self, lines, i, first):
        kind = "ol" if first[2].endswith(".") else "ul"
        items = []
        while i < len(lines) and isinstance(lines[i], str) and (item := _LIST.match(lines[i])):
            if item[1] != first[1] or item[2].endswith(".") != first[2].endswith("."):
                break
            content = self.inline(item[3])
            i += 1
            while i < len(lines) and isinstance(lines[i], str) and (child := _LIST.match(lines[i])) and len(child[1]) > len(first[1]):
                nested, i = self.listing(lines, i, child)
                content += nested
            items.append(f"<li>{content}</li>")
        return f"<{kind}>{''.join(items)}</{kind}>", i

    def blocks(self, lines):
        output = []
        paragraph = []

        def flush():
            if paragraph:
                output.append("<p>" + self.inline("\n".join(paragraph)) + "</p>")
                paragraph.clear()

        i = 0
        while i < len(lines):
            line = lines[i]
            i += 1
            if isinstance(line, tuple):
                block = f"<pre><code{line[0]}>{line[1]}</code></pre>"
            elif not line.strip():
                flush()
                continue
            elif heading := _HEADING.match(line):
                if self.title is None:
                    self.title = heading[2]
                tag = f"h{len(heading[1])}"
                block = f'<{tag} id="{_unique(heading[2], self.ids)}">{self.inline(heading[2])}</{tag}>'
            elif _RULE.match(line):
                block = "<hr>"
            elif line.startswith(">"):
                quoted = [line[1:].lstrip()]
                while i < len(lines) and isinstance(lines[i], str) and lines[i].startswith(">"):
                    quoted.append(lines[i][1:].lstrip())
                    i += 1
                block = f"<blockquote>{self.blocks(self.collect(quoted))}</blockquote>"
            elif item := _LIST.match(line):
                block, i = self.listing(lines, i - 1, item)
            elif "|" in line and i < len(lines) and isinstance(lines[i], str) and len(_cells(line)) == len(_cells(lines[i])) and all(re.fullmatch(":?-+:?", c) for c in _cells(lines[i])):
                i += 1
                head = "".join(f"<th>{self.inline(c)}</th>" for c in _cells(line))
                rows = []
                while i < len(lines) and isinstance(lines[i], str) and "|" in lines[i]:
                    rows.append("<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in _cells(lines[i])) + "</tr>")
                    i += 1
                block = f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
            else:
                paragraph.append(line)
                continue
            flush()
            output.append(block)
        flush()
        return "\n".join(output)

    def convert(self, text):
        body = self.blocks(self.collect(text.splitlines()))
        if self.notes:
            notes = "".join(f'<li id="fn-{slug}">{self.inline(content)} <a href="#fnref-{slug}" class="footnote-backref">↩</a></li>' for _, slug, content in self.notes.values())
            body += f'\n<section class="footnotes"><ol>{notes}</ol></section>'
        return body


def markdown_to_html(markdown_text: str) -> str:
    return _Markdown().convert(markdown_text)


def render_html(markdown_text: str, *, theme: str = DEFAULT_THEME, title: str | None = None, themes_dir: Path | None = None, facets_dir: Path | None = None) -> str:
    css = load_theme_css(theme, themes_dir=themes_dir, facets_dir=facets_dir)
    document = _Markdown()
    body = document.convert(markdown_text)
    heading = title if title is not None else document.title or "Document"
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{escape(heading)}</title>
<style>{css}
{SHARED_STYLESHEET}</style></head>
<body><main>{body}</main></body></html>
"""


async def render_pdf(
    markdown_text: str,
    *,
    output_path: Path,
    pdf_argv: list[str] | None,
    exec_: ProcessExec,
    cwd: Path,
    env: Mapping[str, str],
    theme: str = DEFAULT_THEME,
    title: str | None = None,
    themes_dir: Path | None = None,
    facets_dir: Path | None = None,
    host_command_lock=None,
    timeout: float | None = 120.0,
) -> Path:
    if not pdf_argv:
        raise RenderError("Set documents.render.pdf to an argv list in <workspace>/workspace.yaml")
    html = render_html(markdown_text, theme=theme, title=title, themes_dir=themes_dir, facets_dir=facets_dir)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=output_path.parent, suffix=".html", delete_on_close=False) as temp:
            temp.write(html.encode())
            temp.close()
            paths = {"{input}": temp.name, "{output}": str(output_path)}
            if any(key in arg for key in paths for arg in pdf_argv):
                argv = [re.sub(r"\{(?:input|output)\}", lambda match: paths[match[0]], arg) for arg in pdf_argv]
            else:
                argv = [*pdf_argv, *paths.values()]
            async with host_command_lock or nullcontext():
                previous = output_path.stat() if output_path.exists() else None
                rc, _, stderr = await exec_.run(argv, cwd=cwd, env=env, timeout=timeout)
                if rc:
                    raise RenderError(f"Check documents.render.pdf: exited {rc}: {stderr.strip()}")
                result = output_path.stat()
                unchanged = previous and previous.st_ino == result.st_ino and previous.st_mtime_ns == result.st_mtime_ns
                if not output_path.is_file() or not result.st_size or unchanged:
                    raise RenderError(f"Check documents.render.pdf: no new nonempty PDF at {output_path}")
    except (ExecutableNotFound, OSError) as exc:
        raise RenderError(f"Check documents.render.pdf: {type(exc).__name__} {exc}") from exc
    return output_path


async def render_document(
    input_path: Path,
    *,
    fmt: str = "html",
    theme: str | None = None,
    output_path: Path | None = None,
    documents: DocumentsConfig | None = None,
    workspace_dir: Path | None = None,
    exec_: ProcessExec | None = None,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    themes_dir: Path | None = None,
    host_command_lock=None,
    timeout: float | None = 120.0,
) -> dict:
    if fmt not in FACET_TAGS["format"]:
        raise RenderError(f"Choose a format from {', '.join(FACET_TAGS['format'])}")
    if fmt == "markdown" and theme is not None:
        raise RenderError("Remove --theme or choose html or pdf")
    try:
        raw = input_path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise RenderError(f"Provide a readable UTF-8 input at {input_path}: {exc}") from exc

    documents = documents or DocumentsConfig()
    cwd = cwd or Path.cwd()
    facets_dir = (workspace_dir or cwd) / documents.facets_dir if documents.facets_dir else None
    result = {"format": fmt, "theme": theme, "input": str(input_path)}
    try:
        if fmt == "markdown":
            if output_path is None:
                return dict(result, output=None, bytes=len(raw), content=text)
            atomic_write(output_path, text)
            size = len(raw)
        else:
            chosen = DEFAULT_THEME if theme is None else theme
            result["theme"] = chosen
            output_path = output_path or input_path.with_suffix("." + fmt)
            if output_path.resolve() == input_path.resolve():
                raise RenderError("Choose --out different from the input")
            if fmt == "html":
                html = render_html(text, theme=chosen, themes_dir=themes_dir, facets_dir=facets_dir)
                atomic_write(output_path, html)
                size = len(html.encode())
            else:
                await render_pdf(
                    text,
                    output_path=output_path,
                    pdf_argv=documents.render.pdf,
                    exec_=exec_ or SubprocessExec(),
                    cwd=cwd,
                    env=os.environ if env is None else env,
                    theme=chosen,
                    themes_dir=themes_dir,
                    facets_dir=facets_dir,
                    host_command_lock=host_command_lock,
                    timeout=timeout,
                )
                size = output_path.stat().st_size
    except OSError as exc:
        raise RenderError(f"Choose a writable --out path: {exc}") from exc
    return dict(result, output=str(output_path), bytes=size)
