"""Slide decks: ``template: slides.html`` and the ``slides`` filter (decision 0017)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from markupsafe import Markup

from deedum import (
    App,
    ContentError,
    Page,
    RenderError,
    Site,
    load_pages,
    make_env,
    render_page,
)
from deedum.content import Slide, split_slides

BASE = "https://e.org"
DECK = """---
template: slides.html
---

# Talk

Subtitle

Note: say *hello*

---

## Two

- a
- b

---

> quote

---
"""


def test_splits_on_top_level_rules_and_keeps_the_h1():
    slides = split_slides(DECK.split("---\n", 2)[2])
    assert len(slides) == 3
    assert "<h1>Talk</h1>" in slides[0].body
    assert "<li>a</li>" in slides[1].body
    assert "<hr" not in "".join(s.body for s in slides)


def test_note_paragraph_and_what_follows_become_notes():
    (slide,) = split_slides("# T\n\nshown\n\nNote: first\n\nsecond\n")
    assert "shown" in slide.body
    assert "first" not in slide.body
    assert slide.notes == "<p>first</p>\n<p>second</p>\n"


def test_slide_without_notes_has_empty_notes():
    (slide,) = split_slides("just text\n")
    assert slide.notes == ""


def test_setext_heading_and_nested_rule_do_not_split():
    slides = split_slides("Title\n---\n\n> a\n>\n> ---\n>\n> b\n")
    assert len(slides) == 1
    assert "<h2>Title</h2>" in slides[0].body


def test_empty_slides_are_dropped():
    assert split_slides("---\n\n---\n") == []


def render_deck(root: Path) -> tuple[str, str]:
    (root / "content").mkdir()
    (root / "content" / "talk.md").write_text(DECK)
    site = Site(title="S", base_url=BASE, root=root)
    (page,) = load_pages(site)
    return page.title, render_page(make_env(site), page)


def test_builtin_template_renders_one_section_per_slide(tmp_path: Path):
    title, html = render_deck(tmp_path)
    assert title == "Talk"
    assert len(re.findall(r'<section class="slide" id="\d+">', html)) == 3
    assert '<aside class="notes"><p>say <em>hello</em></p>' in html


def test_builtin_deck_keeps_the_head_and_no_template_syntax(tmp_path: Path):
    _, html = render_deck(tmp_path)
    assert '<link rel="canonical" href="https://e.org/talk/">' in html
    assert not re.search(r"\{\{|\{%", html)


def test_target_can_extend_the_deck_style(tmp_path: Path):
    tpl = tmp_path / "templates"
    tpl.mkdir()
    (tpl / "slides.html").write_text(
        '{% extends "builtin/slides.html" %}'
        "{% block style %}{{ super() }}:root{--accent:red}{% endblock %}"
    )
    _, html = render_deck(tmp_path)
    assert ":root{--accent:red}" in html
    assert 'class="slide"' in html


def test_deck_with_component_templates_but_no_tags_is_unchanged(tmp_path: Path):
    source = DECK.split("---\n", 2)[2]
    before = split_slides(source)
    folder = tmp_path / "templates" / "_components"
    folder.mkdir(parents=True)
    (folder / "note.html").write_text("<aside>{{ body }}</aside>")
    _, html = render_deck(tmp_path)
    assert split_slides(source) == before
    assert [slide.body in html for slide in before] == [True] * 3


def test_unclosed_component_in_a_deck_fails_at_load(tmp_path: Path):
    folder = tmp_path / "templates" / "_components"
    folder.mkdir(parents=True)
    (folder / "note.html").write_text("<aside>{{ body }}</aside>")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "talk.md").write_text(f"{DECK}\n<note>\n")
    with pytest.raises(ContentError, match=r"talk\.md:\d+: <note> is never closed"):
        load_pages(Site(title="S", base_url=BASE, root=tmp_path))


# ---- components (decision 0022) --------------------------------------------

COMPONENTS = {
    "term": "<pre>{{ text }}</pre>",
    "box": "<aside>{{ body }}</aside>",
    "link": '<a href="{{ url("p/") }}">p</a>',
    "boom": "{{ 1/0 }}",
    "again": "{% for s in page|slides %}{{ s.body }}{% endfor %}",
    "whole": "{{ page.body }}",
}


def component_site(root: Path, **kw) -> Site:
    folder = root / "templates" / "_components"
    folder.mkdir(parents=True)
    for name, text in COMPONENTS.items():
        (folder / f"{name}.html").write_text(text)
    return Site(title="S", base_url=BASE, root=root, **kw)


def deck_page(site: Site, source: str) -> Page:
    """A deck without a file, as ``App.page`` makes it."""
    return App(site).page("d/", title="D", template="slides.html", source=source)


def slides_filter(site: Site) -> Callable[[Page], list[Slide]]:
    return cast("Callable[[Page], list[Slide]]", make_env(site).filters["slides"])


def slides_of(root: Path, source: str) -> list[Slide]:
    site = component_site(root)
    return slides_filter(site)(deck_page(site, source))


def deck_failure(root: Path, source: str) -> RenderError:
    site = component_site(root)
    with pytest.raises(RenderError) as err:
        render_page(make_env(site), deck_page(site, source))
    return err.value


NOISE = """$ ls

---

# not a heading

Note: not notes

```
<box>"""


def test_component_content_never_splits_or_starts_notes(tmp_path: Path):
    source = f"# Talk\n\n<term>\n{NOISE}\n</term>\n\nNote: say\n\n---\n\n## Two\n"
    first, second = slides_of(tmp_path, source)
    text = NOISE.replace("<", "&lt;").replace(">", "&gt;")
    assert first.body == f"<h1>Talk</h1>\n<pre>{text}</pre>\n"
    assert first.notes == "<p>say</p>\n"
    assert second == Slide(body=Markup("<h2>Two</h2>\n"), notes=Markup(""))


def test_content_of_a_deck_file_does_not_change_its_title(tmp_path: Path):
    site = component_site(tmp_path)
    (tmp_path / "content").mkdir()
    source = f"---\ntemplate: slides.html\n---\n<term>\n{NOISE}\n</term>\n\n# Talk\n"
    (tmp_path / "content" / "talk.md").write_text(source)
    (page,) = load_pages(site)
    assert page.title == "Talk"
    assert render_page(make_env(site), page).count('<section class="slide"') == 1


def test_components_in_body_and_notes_nested_too(tmp_path: Path):
    source = (
        "<box>\n*a*\n\n---\n\n<term><b></term>\n</box>\n\n"
        "Note: n\n\n<box>\n<term>{{ 7*7 }}</term>\n</box>\n"
    )
    (slide,) = slides_of(tmp_path, source)
    assert slide.body == (
        "<aside><p><em>a</em></p>\n<hr />\n<pre>&lt;b&gt;</pre>\n</aside>\n"
    )
    assert slide.notes == "<p>n</p>\n<aside><pre>{{ 7*7 }}</pre>\n</aside>\n"


def test_rule_right_after_a_closing_tag_splits(tmp_path: Path):
    slides = slides_of(tmp_path, "<term>a</term>\n---\n<term>b</term>\n")
    assert [s.body for s in slides] == ["<pre>a</pre>\n", "<pre>b</pre>\n"]


def test_link_definitions_are_shared_by_the_deck(tmp_path: Path):
    slides = slides_of(tmp_path, "<box>[a]</box>\n\n---\n\n[a]\n\n[a]: /x\n")
    assert [s.body.count('<a href="/x">a</a>') for s in slides] == [1, 1]


def test_filter_gives_the_same_slides_twice(tmp_path: Path):
    site = component_site(tmp_path)
    page = deck_page(site, "<box>a</box>\n\nNote: n\n\n<term>b</term>\n")
    slides = slides_filter(site)
    first = slides(page)
    assert first == slides(page)
    assert first[0].notes == "<p>n</p>\n<pre>b</pre>\n"


@pytest.mark.parametrize(
    ("kw", "link"), [({}, "/p/"), ({"relative_links": True}, "../p/")]
)
def test_component_links_as_the_deck_does(tmp_path: Path, kw, link: str):
    site = component_site(tmp_path, **kw)
    deck = '{{ url("p/") }} {% for s in page|slides %}{{ s.body }}{% endfor %}'
    (tmp_path / "templates" / "slides.html").write_text(deck)
    out = render_page(make_env(site), deck_page(site, "<link/>\n"))
    assert out == f'{link} <a href="{link}">p</a>\n'


def test_unclosed_component_in_a_deck_without_a_file(tmp_path: Path):
    err = deck_failure(tmp_path, "# D\n\n<box>\nopen\n")
    assert str(err).startswith(
        "cannot render 'slides.html' for page 'd/': "
        "source of page 'd/':3: <box> is never closed"
    )
    assert err.hint == "add </box>, inside the same list item or quote as the tag"


@pytest.mark.parametrize("source", ["<boom/>\n", "x\n\nNote: n\n\n<boom/>\n"])
def test_failing_component_in_a_deck_is_named_once(tmp_path: Path, source: str):
    assert str(deck_failure(tmp_path, source)) == (
        "cannot render component '_components/boom.html' for page 'd/': "
        "ZeroDivisionError: division by zero (_components/boom.html, line 1)"
    )


def test_component_reading_the_slides_it_is_on(tmp_path: Path):
    message = str(deck_failure(tmp_path, "# D\n\n<again/>\n"))
    assert message == (
        "cannot render component '_components/again.html' for page 'd/': "
        "it reads the slides of page 'd/' while rendering the slides "
        "(_components/again.html, line 1)"
    )


@pytest.mark.parametrize(
    ("template", "name", "part"),
    [("slides.html", "whole", "body"), ("page.html", "again", "slides")],
)
def test_cycle_between_slides_and_body(tmp_path: Path, template, name, part):
    site = component_site(tmp_path)
    (tmp_path / "content").mkdir()
    source = f"---\ntemplate: {template}\n---\n<{name}/>\n"
    (tmp_path / "content" / "d.md").write_text(source)
    (page,) = load_pages(site)
    with pytest.raises(RenderError, match=f"it reads the {part} of page 'd/'") as err:
        render_page(make_env(site), page)
    assert f"component '_components/{name}.html' for page 'd/'" in str(err.value)
