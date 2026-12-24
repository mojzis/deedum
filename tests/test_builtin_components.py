"""The shipped ``terminal`` and ``callout`` components (decision 0022)."""

from __future__ import annotations

import datetime as dt
import html as html_lib
import re
from pathlib import Path

import pytest

from deedum import RenderError, Site, load_pages, make_env, render_page
from deedum.app import build

BASE = "https://e.org"
NOW = dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt.UTC)
OWN = "<!doctype html><html><body><main>{{ page.body }}</main></body></html>"
TEMPLATES = ["page.html", "own.html", "slides.html"]
WORD = "x" * 300
COLORS = {"note": "#3b82f6", "tip": "#16a34a", "warning": "#d97706"}


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def render(root: Path, source: str, template: str = "own.html") -> str:
    """The built HTML of page ``x/`` holding ``source``."""
    put(root / "templates" / "own.html", OWN)
    put(root / "content" / "x.md", f"---\ntemplate: {template}\n---\n{source}\n")
    site = Site(title="T", base_url=BASE, root=root)
    (page,) = load_pages(site)
    return render_page(make_env(site, now=NOW), page)


def failure(root: Path, source: str, template: str = "own.html") -> str:
    with pytest.raises(RenderError) as err:
        render(root, source, template)
    return str(err.value)


def pre_text(html: str) -> str:
    (content,) = re.findall(r"<pre [^>]*>(.*?)</pre>", html, re.DOTALL)
    return html_lib.unescape(content)


def bar_text(html: str) -> str:
    """All text of a terminal before its ``<pre>``."""
    bar = html[html.index('<div class="deedum-terminal"') : html.index("<pre ")]
    return html_lib.unescape(re.sub(r"<[^>]*>", "", bar)).strip()


def heading(html: str) -> str:
    """The bold first line of the only callout."""
    (line,) = re.findall(r'<div style="font-weight:bold">(.*?)</div>', html)
    return html_lib.unescape(line)


# ---- terminal --------------------------------------------------------------


@pytest.mark.parametrize("template", TEMPLATES)
def test_terminal_shows_its_text_exactly(tmp_path, template):
    text = (
        "$ ls <b> & &amp; {{ 7*7 }}\n\n---\n\n# x\n\nNote: y\n"
        f"  </pre><script>x</script>\n<callout>\n{WORD}"
    )
    html = render(tmp_path, f"<terminal>\n{text}\n</terminal>", template)
    assert pre_text(html) == text
    assert "<script>x" not in html
    assert "<terminal" not in html


@pytest.mark.parametrize(
    ("attrs", "text"),
    [("", ""), (' title=""', ""), (' title="a &lt; b"', "a < b")],
)
def test_terminal_bar_holds_only_the_title(tmp_path, attrs, text):
    assert bar_text(render(tmp_path, f"<terminal{attrs}>x</terminal>")) == text


# ---- callout ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("attrs", "kind", "first"),
    [
        ("", "note", "Note"),
        (' type="note"', "note", "Note"),
        (' type="tip"', "tip", "Tip"),
        (' type="warning"', "warning", "Warning"),
        (' type="tip" title=""', "tip", "Tip"),
        (' type="tip" title=" "', "tip", "Tip"),
        (' title="Mine"', "note", "Mine"),
        (' type="warning" title="Mine"', "warning", "Mine"),
    ],
)
@pytest.mark.parametrize("template", TEMPLATES)
def test_callout_label_and_color(tmp_path, template, attrs, kind, first):
    html = render(tmp_path, f"<callout{attrs}>a *b*</callout>", template)
    assert heading(html) == first
    assert "<p>a <em>b</em></p>" in html
    used = {name for name, color in COLORS.items() if f"solid {color}" in html}
    assert used == {kind}


@pytest.mark.parametrize(
    ("attrs", "why"),
    [
        ('type="danger"', "type 'danger' is not allowed"),
        ('type="Tip"', "type 'Tip' is not allowed"),
        ('type=""', "type '' is not allowed"),
        ('type="True"', "type 'True' is not allowed"),
        ("type", "type without a value is not allowed"),
    ],
)
@pytest.mark.parametrize("template", ["own.html", "slides.html"])
def test_callout_refuses_any_other_type(tmp_path, template, attrs, why):
    message = failure(tmp_path, f"<callout {attrs}>x</callout>", template)
    assert message.startswith(
        "cannot render component '_components/callout.html' for page 'x/': "
        f"{why}: use note, tip or warning (_components/callout.html, line "
    )


# ---- both ------------------------------------------------------------------


@pytest.mark.parametrize("name", ["terminal", "callout"])
def test_title_without_a_value_fails(tmp_path, name):
    message = failure(tmp_path, f"<{name} title>x</{name}>")
    assert f"component '_components/{name}.html' for page 'x/'" in message
    assert "title needs a value" in message


@pytest.mark.parametrize("name", ["terminal", "callout"])
def test_title_is_escaped(tmp_path, name):
    source = f"<{name} title='\"</div><script>x</script>'>x</{name}>"
    html = render(tmp_path, source)
    assert "<script>" not in html
    assert "&#34;&lt;/div&gt;&lt;script&gt;x" in html


@pytest.mark.parametrize("name", ["terminal", "callout"])
def test_output_needs_nothing_from_outside(tmp_path, name):
    html = render(tmp_path, f'<{name} title="t">x</{name}>')
    assert f'class="deedum-{name}"' in html
    assert not re.search(r"<style|<script|<img|<link|url\(|//|\sid=", html)


@pytest.mark.parametrize("name", ["terminal", "callout"])
def test_root_may_shrink_in_width_but_not_in_height(tmp_path, name):
    html = render(tmp_path, f"<{name}>x</{name}>")
    (style,) = re.findall(rf'<div class="deedum-{name}" style="([^"]*)"', html)
    rules = style.split(";")
    assert {"flex:0 1 auto", "min-width:0", "min-height:max-content"} <= set(rules)
    assert "flex:none" not in rules


@pytest.mark.parametrize("template", TEMPLATES)
def test_terminal_in_a_callout(tmp_path, template):
    source = "<callout>\n<terminal>\n<callout>\n</terminal>\n</callout>"
    html = render(tmp_path, source, template)
    assert pre_text(html) == "<callout>"
    assert html.count('class="deedum-callout"') == 1


BOTH = '<terminal title="one">\na\n</terminal>\n\n<callout>*b*</callout>'


@pytest.mark.parametrize("template", TEMPLATES)
def test_site_components_replace_the_shipped_ones(tmp_path, template):
    folder = tmp_path / "templates" / "_components"
    put(folder / "terminal.html", "<b>MINE {{ text }}</b>")
    put(folder / "callout.html", "<b>MINE {{ body }}</b>")
    html = render(tmp_path, BOTH, template)
    assert "<b>MINE a</b>" in html
    assert "<b>MINE <p><em>b</em></p>\n</b>" in html
    assert "deedum-" not in html


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize(
    ("name", "bar", "first"),
    [("terminal", "EXT one", "Note"), ("callout", "one", "EXT Note")],
)
def test_site_component_extends_the_shipped_one(tmp_path, template, name, bar, first):
    plain = render(tmp_path, BOTH, template)
    put(
        tmp_path / "templates" / "_components" / f"{name}.html",
        f'{{% extends "builtin/_components/{name}.html" %}}'
        "{% block title %}EXT {{ super() }}{% endblock %}",
    )
    html = render(tmp_path, BOTH, template)
    assert (bar_text(html), heading(html)) == (bar, first)
    assert html.replace("EXT ", "") == plain


def build_files(site: Site, out: Path) -> dict[str, bytes]:
    build(site, out, now=NOW)
    files = [p for p in out.rglob("*") if p.is_file()]
    return {p.relative_to(out).as_posix(): p.read_bytes() for p in files}


def test_two_builds_are_identical(tmp_path):
    put(tmp_path / "content" / "p.md", f"# P\n\n{BOTH}\n")
    put(tmp_path / "content" / "d.md", f"---\ntemplate: slides.html\n---\n{BOTH}\n")
    site = Site(title="T", base_url=BASE, root=tmp_path)
    first = build_files(site, tmp_path / "one")
    assert first == build_files(site, tmp_path / "two")
    assert b"deedum-terminal" in first["p/index.html"]
    assert b"deedum-callout" in first["d/index.html"]
