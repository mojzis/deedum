"""Tag components in markdown: parsing, rendering, errors (decision 0022)."""

from __future__ import annotations

import copy
import datetime as dt
import pickle
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import jinja2
import pytest
from markupsafe import Markup

from deedum import (
    Builder,
    ContentError,
    DeedumError,
    Page,
    RenderError,
    Site,
    build_collections,
    head_tags,
    load_pages,
    make_env,
    render_page,
)
from deedum.components import (
    MD,
    Library,
    UnrenderedBody,
    active,
    parse,
    render_tokens,
)
from deedum.components import Scope as ParseScope

NOW = dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt.UTC)
NOTE = '<aside class="note" data-t="{{ attrs.title|default("") }}">{{ body }}</aside>'
TERM = '<pre class="term">{{ text }}</pre>'
DUMP = "{% for k, v in attrs|items %}[{{ k }}={{ v }}]{% endfor %}"
TEMPLATES = {"note": NOTE, "term": TERM, "dump": DUMP}


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def bare_site(root: Path, **kw) -> Site:
    return Site(title="T", base_url="https://e.org", root=root, **kw)


def make_site(
    root: Path,
    pages: Mapping[str, str],
    components: Mapping[str, str] = TEMPLATES,
    **kw,
) -> Site:
    for name, text in pages.items():
        put(root / "content" / name, text)
    for name, text in components.items():
        put(root / "templates" / "_components" / f"{name}.html", text)
    put(root / "templates" / "page.html", "{{ page.body|trim }}")
    return bare_site(root, **kw)


def html(root: Path, source: str, components: Mapping[str, str] = TEMPLATES) -> str:
    """The body of a page holding ``source``, rendered through its template."""
    site = make_site(root, {"x.md": source}, components)
    (page,) = load_pages(site)
    return render_page(make_env(site, now=NOW), page)


def load_error(root: Path, source: str) -> str:
    with pytest.raises(ContentError) as err:
        load_pages(make_site(root, {"b.md": source}))
    return str(err.value)


def render_failure(root: Path, component: str) -> str:
    """The message when a page uses a component whose template is ``component``."""
    with pytest.raises(RenderError) as err:
        html(root, "<bad>\nx\n</bad>\n", {"bad": component})
    return str(err.value)


# ---- syntax ----------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "<note>\nhi\n</note>\n",
        "<note>\nhi\n</note>",
        "<note>hi</note>\n",
        "<note\t>hi</note >  \n",
        "   <note>\n   hi\n   </note>\n",
        "para\n<note>\nhi\n</note>\nafter\n",
        "- item\n\n  <note>\n  hi\n  </note>\n",
        "- <note>\n  hi\n  </note>\n",
        "> <note>\n> hi\n> </note>\n",
        "> quote\n<note>\nhi\n</note>\n",
        "| a |\n| - |\n| b |\n\n<note>hi</note>\n",
        "[r]: /x\n<note>hi</note>\n",
        "<note>\r\nhi\r\n</note>\r\n",
        "\ufeff<note>\nhi\n</note>\n",
    ],
)
def test_forms_and_containers(tmp_path, source):
    out = html(tmp_path, source)
    assert out.count('<aside class="note" data-t=""><p>hi</p>\n</aside>') == 1
    assert "note&gt;" not in out
    assert "</note" not in out


@pytest.mark.parametrize(
    "source", ["<note/>", '<note title="" />\n', "<note></note>", "<note>\n\n</note>"]
)
def test_self_closing_and_empty(tmp_path, source):
    assert html(tmp_path, source) == '<aside class="note" data-t=""></aside>'


def test_component_directly_after_a_paragraph_keeps_both(tmp_path):
    out = html(tmp_path, "before\n<note>hi</note>\nafter\n")
    assert out.startswith("<p>before</p>\n<aside")
    assert out.endswith("</aside>\n<p>after</p>")


@pytest.mark.parametrize(
    "source",
    [
        "```\n<note>\n```\n",
        "    <note>\n",
        "`<note>`\n",
        "para `<note>` more\n",
    ],
)
def test_tags_in_code_are_literal(tmp_path, source):
    # Unclosed on purpose: only a component tag would fail.
    out = html(tmp_path, source)
    assert out.count("&lt;note&gt;") == 1
    assert "aside" not in out


@pytest.mark.parametrize(
    "source",
    [
        "<other>\n\nx\n\n</other>\n",
        "<Note>\n\nx\n",
        "<notes>\n\nx\n",
        "<note_x>\n\nx\n",
        "<note:x>\n",
        "a <note>b</note> c\n",
        "<div>\n<note>\n</div>\n",
        "<!--\n<note>\n-->\n",
        "</note>\n",
    ],
)
def test_other_tags_are_untouched(tmp_path, source):
    (page,) = load_pages(make_site(tmp_path, {"x.md": source}))
    assert type(page.body) is Markup
    assert page.body == MD.render(source)


def test_without_a_template_the_tag_is_raw_html(tmp_path):
    source = "<note>\nnever closed\n"
    assert html(tmp_path, source, {}) == source.rstrip()


def test_content_does_not_end_a_component(tmp_path):
    body = "a\n\n# x\n\n---\n\nNote: n\n\n```\nf\n\n<b>\n  <note>"
    out = html(tmp_path, f"<term>\n{body}\n</term>\n\nafter\n")
    escaped = body.replace("<", "&lt;").replace(">", "&gt;")
    assert out == f'<pre class="term">{escaped}</pre>\n<p>after</p>'


def test_first_closing_tag_ends_the_component(tmp_path):
    out = html(tmp_path, "<term>\n<term>\n</term>\nrest\n")
    assert out == '<pre class="term">&lt;term&gt;</pre>\n<p>rest</p>'


# ---- attributes ------------------------------------------------------------


@pytest.mark.parametrize(
    ("attrs", "expected"),
    [
        ("a=\"1\" b='2' c", "[a=1][b=2][c=True]"),
        ('a="it\'s > / ok"', "[a=it&#39;s &gt; / ok]"),
        ('Data-X_1="v" :y', "[Data-X_1=v][:y=True]"),
        ('a="x &amp; y"', "[a=x &amp; y]"),
        ('a="&amp;lt;"', "[a=&amp;lt;]"),
        ('a="&#65;&#x42;&eacute;"', "[a=ABé]"),
        ('a="?a=1&copy=2"', "[a=?a=1&amp;copy=2]"),
        ('a="&notit;"', "[a=&amp;notit;]"),
        ('a="{{ 7*7 }}"', "[a={{ 7*7 }}]"),
        ('a="<b>"', "[a=&lt;b&gt;]"),
    ],
)
def test_attributes(tmp_path, attrs, expected):
    assert html(tmp_path, f"<dump {attrs} />\n") == expected


def test_bare_attribute_is_true(tmp_path):
    out = html(tmp_path, "<c open />", {"c": "{{ attrs.open is true }}"})
    assert out == "True"


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ('{{ attrs.items }}|{{ attrs["items"] }}|{{ attrs.title }}', "3|3|x"),
        ('{{ attrs.keys|default("-") }}|{{ attrs["keys"]|default("-") }}', "-|-"),
        ("{{ attrs.get is defined }}", "False"),
        (
            "{% for k, v in attrs|items %}{{ k }}={{ v }};{% endfor %}",
            "items=3;title=x;",
        ),
        ("<i{{ attrs|xmlattr }}>", '<i items="3" title="x">'),
        ('{{ "items" in attrs }} {{ "keys" in attrs }}', "True False"),
        ("{% macro m(a) %}{{ a.items }}{% endmacro %}{{ m(attrs) }}", "3"),
    ],
)
def test_attributes_named_like_dict_methods(tmp_path, template, expected):
    assert html(tmp_path, '<c items="3" title="x" />', {"c": template}) == expected


@pytest.mark.parametrize(
    "use",
    ["attrs.items", 'attrs["items"]', "attrs.items()", 'attrs.get("title")'],
)
def test_dict_methods_of_attrs_are_undefined(tmp_path, use):
    with pytest.raises(RenderError, match=r"component '_components/c\.html'.*no attr"):
        html(tmp_path, '<c title="x" />', {"c": f"{{{{ {use} }}}}"})


@pytest.mark.parametrize("use", ["attrs.nope", 'attrs["nope"]'])
def test_missing_attribute_speaks_of_the_tag(tmp_path, use):
    message = render_failure(tmp_path, f"{{{{ {use} }}}}")
    assert "for page 'x/': the tag has no attribute 'nope' (" in message
    assert "deedum.components" not in message


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ('{{ attrs.nope|default("d") }}', "d"),
        ('{{ attrs.a|default("d") }}', "v"),
        ("{{ attrs.nope is defined }} {{ attrs.a is defined }}", "False True"),
    ],
)
def test_missing_attribute_can_have_a_default(tmp_path, template, expected):
    assert html(tmp_path, '<c a="v" />', {"c": template}) == expected


@pytest.mark.parametrize(
    ("tag", "needle"),
    [
        ("<note a=1>", "quoted value for the attribute 'a'"),
        ("<note a=>", "quoted value for the attribute 'a'"),
        ('<note a="1>', "quoted value for the attribute 'a'"),
        ('<note a="1" a="2">', "the attribute 'a' twice"),
        ("<note a a>", "the attribute 'a' twice"),
        ('<note a="1"b="2">', "space before the attribute 'b'"),
        ("<note 1a>", "malformed attribute at '1a>'"),
        ('<note a = "1">', "malformed attribute at '= \"1\">'"),
        ("<note / >", "malformed attribute at '/ >'"),
        ("<note", "does not end on its line"),
        ('<note a="1"', "does not end on its line"),
    ],
)
def test_malformed_tags(tmp_path, tag, needle):
    message = load_error(tmp_path, f"ok\n\n{tag}\nx\n</note>\n")
    assert message.startswith("content/b.md:3: <note> ")
    assert needle in message


@pytest.mark.parametrize(
    ("source", "line"),
    [
        ("<note>x</note> tail\n", 1),
        ("<note>\nx\n</note> tail\n", 3),
        ("\n<note /> tail\n", 2),
    ],
)
def test_text_after_the_closing_tag(tmp_path, source, line):
    message = load_error(tmp_path, source)
    assert message == (
        f"content/b.md:{line}: <note> has text after its closing tag: 'tail'"
    )


# ---- unclosed tags and line numbers ----------------------------------------


@pytest.mark.parametrize(
    ("source", "line"),
    [
        ("---\ntitle: B\n---\n\nok\n\n<note>\nnever closed\n", 7),
        ("---\r\ntitle: B\r\n---\r\n\r\nok\r\n\r\n<note>\r\nx\r\n", 7),
        ("\ufeff---\ntitle: B\n---\n<note>", 4),
        ("ok\n\n<note>", 3),
        ("- a\n\n  <note>\n  x\n\nout\n\n</note>\n", 3),
        ("> a\n> <note>\n> x\n\n</note>\n", 2),
        ("> <note>\nlazy\n> </note>\n", 1),
        # nested, after dropped blank lines and dedented
        ("<note>\n\n\n    ok\n\n    <term>\n</note>\n", 6),
        ("- x\n\n  <note>\n    > <term>\n  </note>\n", 4),
        ("<note><term></note>\n", 1),
        ("ok\n\n<note>\n<note>\n</note>\n</note>\n", 4),
        ("---\na: 1\n\n---\n<note>\n<box>\n\n<term>\n</box>\n</note>\n", 8),
    ],
)
def test_unclosed_names_the_line_in_the_file(tmp_path, source, line):
    put(tmp_path / "templates" / "_components" / "box.html", "{{ body }}")
    message = load_error(tmp_path, source)
    assert message.startswith(f"content/b.md:{line}: <")
    assert message.endswith("> is never closed")


def test_nested_malformed_tag_fails_at_load(tmp_path):
    message = load_error(tmp_path, "<note>\n\n  <term a=1>\n  </term>\n</note>\n")
    assert message.startswith("content/b.md:3: <term> needs a quoted value")


def test_text_only_content_is_never_parsed(tmp_path):
    out = html(tmp_path, "<term>\n<note a=1>\n{{ 7*7 }} {% if %}\n</term>\n")
    assert out == '<pre class="term">&lt;note a=1&gt;\n{{ 7*7 }} {% if %}</pre>'


# ---- text and body ---------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("<term>\n\n    a\n      b\n\n    c\n\n</term>", "a\n  b\n\nc"),
        ("  <term>a\n  b\n    c</term>", "a\nb\n  c"),
        ("<term>a\n    b\n</term>", "a\n    b"),
        ("   <term>a\n b\n</term>", "a\nb"),
        ("<term>\n\ta\n\t\tb\n</term>", "a\n\tb"),
        ("- <term>\n    a\n  b\n  </term>", "  a\nb"),
        ("> <term>\n>\n>   a\n>    b\n> </term>", "a\n b"),
    ],
)
def test_text_is_dedented_and_trimmed(tmp_path, source, text):
    assert f'<pre class="term">{text}</pre>' in html(tmp_path, source)


def test_text_is_a_plain_string(tmp_path):
    components = {"c": "{{ text is escaped }} {{ text }} {{ body is escaped }}"}
    out = html(tmp_path, "<c>\n<b>\n</c>", components)
    assert out == "False &lt;b&gt; True"


def test_nested_components_and_markdown(tmp_path):
    out = html(tmp_path, "<note>\n*a*\n\n<term>\n$ x\n</term>\n</note>\n")
    assert "<p><em>a</em></p>\n" in out
    assert '<pre class="term">$ x</pre>\n</aside>' in out


def test_page_references_work_inside_and_inner_ones_stay_local(tmp_path):
    source = "<note>\n[in] [out]\n\n[in]: /in\n</note>\n\n[in] after\n\n[out]: /out\n"
    out = html(tmp_path, source)
    assert '<p><a href="/in">in</a> <a href="/out">out</a></p>' in out
    assert "<p>[in] after</p>" in out


@pytest.mark.parametrize(
    "source",
    [
        "<note>\n[a]\n\n[a]: /in\n</note>\n\n[a]: /page\n\n[a]\n",
        "[a]: /page\n\n[a]\n\n<note>\n[a]\n\n[a]: /in\n</note>\n",
    ],
)
def test_page_reference_wins_over_the_same_one_inside(tmp_path, source):
    out = html(tmp_path, source)
    assert out.count('<a href="/page">a</a>') == 2
    assert out.count("<a href=") == 2


# ---- which templates use ``body`` ------------------------------------------


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{{ body }}", True),
        ("{{ text }} body {# body #}", False),
        ("{% if false %}{{ body|nofilter }}{% endif %}", True),
        ("{{ text|nofilter }}", False),
        ('{% extends "with.html" %}', True),
        ('{% include "with.html" %}', True),
        ('{% include ["gone.html", "with.html"] %}', True),
        ('{% import "with.html" as m %}', True),
        ('{% from "with.html" import m %}', True),
        ('{% include "loop.html" %}', False),
        ('{% include "gone.html" ignore missing %}', False),
        ("{% include attrs.name %}", True),
    ],
)
def test_body_use_is_found_statically(template, expected):
    loader = jinja2.DictLoader(
        {
            "_components/c.html": template,
            "with.html": "{% macro m() %}{{ body }}{% endmacro %}",
            "loop.html": '{% include "loop.html" %}',
        }
    )
    assert Library(loader).uses_body("c") is expected


def test_override_extends_another_template(tmp_path):
    put(tmp_path / "templates" / "base.html", "<i>{% block b %}{% endblock %}</i>")
    child = '{% extends "base.html" %}{% block b %}{{ body }}{% endblock %}'
    assert html(tmp_path, "<c>x</c>", {"c": child}) == "<i><p>x</p>\n</i>"


# ---- component templates: context and errors -------------------------------


def test_component_context_and_globals(tmp_path):
    template = "{{ page.url }} {{ site.title }} {{ now.year }} {{ url('a/') }}"
    assert html(tmp_path, "<c/>", {"c": template}) == "x/ T 2026 /a/"


@pytest.mark.parametrize(
    ("template", "needle"),
    [
        ("{{ attrs.nope }}", "nope"),
        ("{{ extra }}", "'extra' is undefined"),
        ("{{ 1/0 }}", "ZeroDivisionError"),
        ("{{ text + 1 }}", "TypeError"),
        ("{{ text|nofilter }}", "nofilter"),
        ("{% if %}", "Expected an expression"),
        ("{{ page.body }}", "reads the body of page 'x/'"),
        ("{{ body }}{{ attrs.nope }}", "nope"),
    ],
)
def test_component_failure_names_template_and_page(tmp_path, template, needle):
    message = render_failure(tmp_path, template)
    prefix = "cannot render component '_components/bad.html' for page 'x/': "
    assert message.startswith(prefix)
    assert needle in message
    assert "(_components/bad.html, line 1)" in message
    assert "RecursionError" not in message


@pytest.mark.parametrize(
    ("page_template", "component"),
    [("{{ fail() }}", ""), ("{{ page.body }}", "{{ fail() }}")],
)
def test_hint_of_an_error_in_a_template_is_kept(tmp_path, page_template, component):
    site = make_site(tmp_path, {"x.md": "<c/>"}, {"c": component})
    put(tmp_path / "templates" / "page.html", page_template)
    (page,) = load_pages(site)

    def fail() -> str:
        raise DeedumError("x", hint="h")

    env = make_env(site)
    helpers: dict[str, Any] = {"fail": fail}
    env.globals.update(helpers)
    with pytest.raises(RenderError) as err:
        render_page(env, page)
    assert err.value.hint == "h"


def test_unreadable_component_template_fails_at_load(tmp_path):
    site = make_site(tmp_path, {"x.md": "<bad/>"})
    (tmp_path / "templates" / "_components" / "bad.html").write_bytes(b"\xff")
    with pytest.raises(RenderError, match=r"_components/bad\.html.*UnicodeDecodeError"):
        load_pages(site)


def test_syntax_error_surfaces_at_load(tmp_path):
    site = make_site(tmp_path, {"x.md": "<bad/>"}, {"bad": "\n{% if %}"})
    with pytest.raises(RenderError, match=r"'_components/bad\.html' for page 'x/'"):
        load_pages(site)


def test_error_in_a_nested_component_names_the_inner_one(tmp_path):
    components = {"outer": "{{ body }}", "inner": "{{ attrs.nope }}"}
    with pytest.raises(RenderError, match=r"component '_components/inner\.html'"):
        html(tmp_path, "<outer>\n<inner/>\n</outer>", components)


def test_context_variables_do_not_reach_components(tmp_path):
    site = make_site(tmp_path, {"x.md": "<c/>"}, {"c": "{{ extra }}"})
    (page,) = load_pages(site)
    with pytest.raises(RenderError, match="'extra' is undefined"):
        render_page(make_env(site), page, extra="v")


def test_cycle_through_collections(tmp_path):
    listing = "{% for p in collections.blog %}{{ p.body }}{% endfor %}"
    pages = {"blog/a.md": "<all/>", "blog/b.md": "<all/>"}
    site = make_site(tmp_path, pages, {"all": listing})
    loaded = load_pages(site)
    env = make_env(site, collections=build_collections(loaded))
    with pytest.raises(RenderError) as err:
        render_page(env, loaded[0])
    assert "component '_components/all.html' for page 'blog/a/'" in str(err.value)
    assert "RecursionError" not in str(err.value)
    # Had a stayed marked as in progress, the component on b would be blamed.
    with pytest.raises(RenderError, match="for page 'blog/a/'"):
        render_page(env, loaded[1])


# ---- where rendered components appear --------------------------------------

BLOG = {
    "index.md": "---\ntemplate: list.html\ntitle: Home\n---\nx\n",
    "blog/a.md": '---\ndate: 2026-01-02\n---\n<note title="q">\n# in\n</note>\n\n# A\n',
}
LISTING = "{% for p in collections.blog %}<li>{{ p.body }}</li>{% endfor %}"
LINK = "<a href=\"{{ url('blog/a/') }}\">{{ url('x/') }}</a>"


def blog(root: Path, components: Mapping[str, str] = TEMPLATES, **kw) -> Site:
    put(root / "templates" / "list.html", LISTING)
    return make_site(root, BLOG, components, feeds=("blog",), llms=True, **kw)


def build(site: Site, pages: list[Page], out: str = "_site") -> Path:
    builder = Builder(site, out, collections=build_collections(pages), now=NOW)
    for page in pages:
        builder.render(page.template, page.url, page=page)
    builder.finish()
    return builder.out


def feed_content(out: Path) -> str:
    entry = ET.parse(out / "blog" / "feed.xml").find(  # noqa: S314 -- our own output
        "{*}entry/{*}content"
    )
    assert entry is not None
    return entry.text or ""


def test_rendered_in_page_collection_and_feed(tmp_path):
    site = blog(tmp_path)
    pages = load_pages(site)
    out = build(site, pages)
    aside = '<aside class="note" data-t="q"><h1>in</h1>\n</aside>'
    assert (out / "blog/a/index.html").read_text() == aside
    assert (out / "index.html").read_text() == f"<li>{aside}\n</li>"
    assert feed_content(out) == f"{aside}\n"
    assert pages[1].title == "A"


def test_llms_files_keep_the_markdown(tmp_path):
    site = blog(tmp_path)
    out = build(site, load_pages(site))
    assert '<note title="q">\n# in\n</note>' in (out / "llms-full.txt").read_text()
    assert '<note title="q">\n# in\n</note>' in (out / "blog/a/index.md").read_text()


def test_feed_renders_a_body_no_template_read(tmp_path):
    site = blog(tmp_path)
    put(tmp_path / "templates" / "page.html", "no body")
    put(tmp_path / "templates" / "list.html", "no list")
    assert '<aside class="note"' in feed_content(build(site, load_pages(site)))


@pytest.mark.parametrize(
    ("kw", "link"),
    [
        ({}, '<a href="/blog/a/">/x/</a>'),
        ({"base_path": "/p/"}, '<a href="/p/blog/a/">/p/x/</a>'),
        ({"relative_links": True}, '<a href="./">../../x/</a>'),
    ],
)
def test_url_is_relative_to_the_containing_page(tmp_path, kw, link):
    site = blog(tmp_path, {"note": LINK}, **kw)
    out = build(site, load_pages(site))
    assert (out / "blog/a/index.html").read_text() == link
    assert (out / "index.html").read_text() == f"<li>{link}\n</li>"


def test_two_builders_over_the_same_pages(tmp_path):
    site = blog(tmp_path, {"note": LINK})
    pages = load_pages(site)
    relative = replace(site, relative_links=True)
    cols = build_collections(pages)
    one = Builder(site, "one", collections=cols, now=NOW)
    two = Builder(relative, "two", collections=cols, now=NOW)
    page = pages[1]
    first = one.render(page.template, page.url, page=page)
    second = two.render(page.template, page.url, page=page)
    one.finish()
    two.finish()
    assert first.read_text() == '<a href="/blog/a/">/x/</a>'
    assert second.read_text() == '<a href="./">../../x/</a>'
    assert "../../x/" not in feed_content(one.out)
    assert "../../x/" in feed_content(two.out)


def test_head_tags_change_nothing(tmp_path):
    site = blog(tmp_path)
    pages = load_pages(site)
    env = make_env(site, now=NOW)
    before = head_tags(site, pages[1])
    first = render_page(env, pages[1])
    assert head_tags(site, pages[1]) == before
    assert render_page(env, pages[1]) == first


def test_body_is_rendered_once_per_environment(tmp_path):
    site = make_site(tmp_path, {"x.md": "<c/>"}, {"c": "{{ 1|tick }}"})
    (page,) = load_pages(site)
    ticks = iter("ab")
    env = make_env(site)
    env.filters["tick"] = lambda _: next(ticks)
    assert [render_page(env, page), render_page(env, page)] == ["a", "a"]


def test_attribute_changes_in_a_filter_do_not_leak(tmp_path):
    template = "{{ attrs|take('a') }}"
    site = make_site(tmp_path, {"x.md": '<c a="1"/>'}, {"c": template})
    (page,) = load_pages(site)

    def render_fresh() -> str:
        env = make_env(site)
        env.filters["take"] = dict.pop
        return render_page(env, page)

    assert [render_fresh(), render_fresh()] == ["1", "1"]


def test_body_is_real_markup_in_templates(tmp_path):
    site = make_site(tmp_path, {"x.md": "<term>ab</term>"})
    put(
        tmp_path / "templates" / "page.html",
        "{{ page.body|striptags }} {{ page.body|length }} {{ 'ab' in page.body }}",
    )
    (page,) = load_pages(site)
    expected = len('<pre class="term">ab</pre>\n')
    assert render_page(make_env(site), page) == f"ab {expected} True"


def test_render_tokens_works_on_its_own(tmp_path):
    site = make_site(tmp_path, {"x.md": "x"})
    (page,) = load_pages(site)
    env = make_env(site)
    assert env.loader is not None
    scope = ParseScope(Library(env.loader), "x.md", "x/")
    out = render_tokens(parse("<term>a</term>", scope), page, env)
    assert out == Markup('<pre class="term">a</pre>\n')


# ---- the unrendered body ---------------------------------------------------


@pytest.fixture
def page(tmp_path) -> Page:
    (loaded,) = load_pages(make_site(tmp_path, {"x.md": "<note>hi</note>\n"}))
    return loaded


@pytest.mark.parametrize(
    "use",
    [
        str,
        len,
        list,
        Markup,
        lambda body: "x" in body,
        lambda body: body[0],
        lambda body: body + "x",
        lambda body: "x" + body,
        lambda body: Markup("x") + body,
        lambda body: f"{body}",
        lambda body: f"{body:>10}",
        lambda body: "%s" % body,  # noqa: UP031 -- the operator is the point
        lambda body: body.strip(),
        lambda body: body.replace("a", "b"),
        lambda body: body.striptags(),
        lambda body: body.__html__(),
        lambda body: body < "x",
    ],
)
def test_unrendered_body_refuses_to_be_text(page, use):
    with pytest.raises(DeedumError, match="rendered during the build"):
        use(page.body)


def test_unrendered_body_in_a_bare_jinja_render(page):
    env = jinja2.Environment(autoescape=True)
    with pytest.raises(DeedumError, match="rendered during the build"):
        env.from_string("{{ page.body }}").render(page=page)


def test_unrendered_body_is_true_and_has_a_safe_repr(page):
    assert page.body
    assert "not rendered yet" in repr(page)
    assert not hasattr(page.body, "no_such_name")


def test_replace_keeps_the_components(tmp_path, page):
    site = bare_site(tmp_path)
    changed = replace(page, title="New")
    assert "<p>hi</p>" in render_page(make_env(site), changed)


@pytest.mark.parametrize(
    "clone",
    [
        copy.copy,
        copy.deepcopy,
        lambda p: pickle.loads(pickle.dumps(p)),  # noqa: S301 -- our own bytes
    ],
)
def test_copies_render_and_compare_equal(tmp_path, page, clone):
    twin = clone(page)
    assert twin == page
    site = bare_site(tmp_path)
    assert "<p>hi</p>" in render_page(make_env(site), twin)


def test_loading_twice_gives_equal_pages(tmp_path, page):
    site = bare_site(tmp_path)
    assert load_pages(site) == [page]
    put(tmp_path / "content" / "x.md", "<note>other</note>\n")
    assert load_pages(site)[0].body != page.body


def test_hash_is_stable_across_rendering(tmp_path, page):
    site = bare_site(tmp_path)
    env = make_env(site)
    env.filters["hash_of"] = hash
    put(tmp_path / "templates" / "page.html", "{{ page|hash_of }}")
    assert render_page(env, page) == str(hash(page))


# ---- comparing pages -------------------------------------------------------


@pytest.mark.parametrize(
    ("loop", "expected"),
    [
        ("for p in collections.blog if p != page", {"a": "[B]", "b": "[A]"}),
        ("for p in collections.blog if p == page", {"a": "[A]", "b": "[B]"}),
        ("for p in [page] if p in collections.blog", {"a": "[A]", "b": "[B]"}),
        ("for p in collections.blog if p not in [page]", {"a": "[B]", "b": "[A]"}),
    ],
)
def test_components_can_compare_pages(tmp_path, loop, expected):
    others = f"{{% {loop} %}}[{{{{ p.title }}}}]{{% endfor %}}"
    pages = {
        f"blog/{name}.md": f"---\ntitle: {name.upper()}\n---\n<others/>\n"
        for name in expected
    }
    site = make_site(tmp_path, pages, {"others": others})
    loaded = load_pages(site)
    env = make_env(site, collections=build_collections(loaded))
    assert {p.url[5]: render_page(env, p) for p in loaded} == expected


def test_comparing_pages_does_not_resolve_bodies(tmp_path, page, monkeypatch):
    site = bare_site(tmp_path)
    (twin,) = load_pages(site)
    put(tmp_path / "content" / "x.md", "<note>other</note>\n")
    other = replace(page, body=load_pages(site)[0].body)

    def refuse(*_args):
        pytest.fail("comparing pages resolved a body")

    monkeypatch.setattr(UnrenderedBody, "resolve", refuse)
    with active(make_env(site)):
        assert page == twin
        assert page != other
        assert other not in [page, twin]


@pytest.mark.parametrize(
    ("change", "equal"),
    [
        ({}, True),
        ({"meta": {"k": 1}}, True),  # compare=False
        ({"title": "New"}, False),
        ({"body": Markup("<p>hi</p>")}, False),
    ],
)
def test_pages_compare_by_every_compared_field(page, change, equal):
    assert (page == replace(page, **change)) is equal


def test_pages_with_plain_bodies_compare_by_body(page):
    plain = replace(page, body=Markup("a"))
    assert plain == replace(page, body=Markup("a"))
    assert plain != replace(page, body=Markup("b"))


def test_pages_are_hashable_and_differ_from_other_types(page):
    assert len({page, replace(page)}) == 1
    assert page != page.url
