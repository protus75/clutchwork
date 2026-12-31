"""Check the installed token files against the HTML renderer."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the shipped light and dark theme CSS files load intact, define the five semantic --doc tokens with distinct palettes, and render inline without changing HTML content or structure.
# relates: [clutch/docs_agent/render.py]
# owner: clutch/docs_agent/render.py
# verified: 150a517e
# hash: cd1ebc4ec345be8d40e489ac801714836c35bbe41c94336107581338b8f91c20

import re
from pathlib import Path

from clutch.docs_agent.render import SHARED_STYLESHEET, load_theme_css, render_html


def test_shipped_themes():
    folder = Path(__file__).resolve().parents[2] / "clutch/specs/doc/themes"
    bodies = []
    palettes = []
    for theme in ("light", "dark"):
        css = load_theme_css(theme)
        html = render_html("# Plan\n\nA & B", theme=theme)
        tokens = dict(re.findall(r"--doc-([\w-]+):\s*([^;]+);", css))
        assert css == (folder / f"{theme}.css").read_text() and f"color-scheme: {theme}" in css, "loaded the wrong shipped theme"
        assert tokens.keys() == {"page", "text", "secondary-surface", "border", "link"}, "missing semantic token"
        palettes.append(tokens)
        assert css in html and SHARED_STYLESHEET in html and not re.search(r"<(link|script)\b", html, re.I), "external or omitted stylesheet or script"
        bodies.append(html.replace(css, ""))
    assert palettes[0] != palettes[1], "identical theme colors"
    assert bodies[0] == bodies[1] and '<main><h1 id="plan">Plan</h1>\n<p>A &amp; B</p></main>' in bodies[0], "theme changed content or structure"
