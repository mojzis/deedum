"""Slide decks: ``template: slides.html`` and the ``slides`` filter (decision 0017)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from deedum import ContentError, Site, load_pages, make_env, render_page
from deedum.content import split_slides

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
