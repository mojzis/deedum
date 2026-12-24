"""Sites in more than one language (decision 0022)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path

import pytest
from typer.testing import CliRunner

import deedum
from deedum import (
    ConfigError,
    ContentError,
    DeedumError,
    Page,
    RenderError,
    Site,
    load_pages,
    load_site,
)
from deedum.app import build
from deedum.check import check_folder
from deedum.cli import app as cli
from deedum.links import link_graph

BASE = "https://ex.org"
PREFIX = "/b/"
ANN = "team/ann/"
ANN_CS = "cs/lide/ann/"
TEAM_CS = "cs/lide/"

TREE = {
    "content/index.md": "# Home\n\nHi.",
    "content/about.md": "# About\n\nUs.",
    "content/team.md": "# Team\n\nAll.",
    "content/team/ann.md": "# Ann\n\nA.",
    "content/team/bob.md": "# Bob\n\nB.",
    "content/cs/index.md": "# Domů\n\nAhoj.",
    "content/cs/team.md": "---\nslug: lide\n---\n# Lidé\n\nVšichni.",
    "content/cs/team/ann.md": "# Anna\n\nA.",
}


def make_site(tmp_path: Path, files: Mapping[str, str], **kw) -> Site:
    root = tmp_path / "site"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    kw.setdefault("languages", ("en", "cs"))
    return Site(title="T", base_url=BASE, root=root, **kw)


def pages_of(tmp_path: Path, files: Mapping[str, str], **kw) -> dict[str, Page]:
    return {p.url: p for p in load_pages(make_site(tmp_path, files, **kw))}


def alternates_of(pages: Mapping[str, Page]) -> dict[str, dict[str, str]]:
    return {url: dict(p.alternates) for url, p in pages.items() if p.alternates}


def built(tmp_path: Path, files: Mapping[str, str], **kw) -> Path:
    out = tmp_path / "out"
    build(make_site(tmp_path, files, **kw), out)
    return out


def rendered(tmp_path: Path, template: str, at: str, **kw) -> str:
    """The output of ``template`` (as page.html) for the page at ``at``."""
    files = TREE | {"templates/page.html": template} | kw.pop("files", {})
    out = built(tmp_path, files, **kw)
    return (out / at / "index.html").read_text(encoding="utf-8")


# ---- config ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "needle"),
    [
        ('languages = "cs"', "expected an array of strings"),
        ("languages = [1]", "expected a string"),
        ('languages = ["en", "cs_CZ"]', "'cs_CZ' is not a language code"),
        ('languages = ["en", "../x"]', "is not a language code"),
        ('languages = ["en", "cs", "CS"]', "'CS' is listed twice"),
        ('languages = ["cs"]', "default language 'en' is not in the list"),
        ('lang = "de"\nlanguages = ["en"]', "default language 'de' is not in"),
    ],
)
def test_config_errors_name_the_file_and_the_key(tmp_path, line, needle):
    config = tmp_path / "deedum.toml"
    config.write_text(f'title = "T"\nbase_url = "{BASE}"\n{line}\n', encoding="utf-8")
    with pytest.raises(ConfigError, match=re.escape(needle)) as err:
        load_site(tmp_path, environ={})
    assert str(config) in str(err.value)
    assert "'languages'" in str(err.value)


def test_config_loads_languages(tmp_path):
    (tmp_path / "deedum.toml").write_text(
        f'title = "T"\nbase_url = "{BASE}"\nlang = "cs"\nlanguages = ["en", "cs"]\n',
        encoding="utf-8",
    )
    assert load_site(tmp_path, environ={}).languages == ("en", "cs")


def test_site_refuses_a_bare_string():
    with pytest.raises(ConfigError, match="must be a list"):
        Site(title="T", base_url=BASE, languages="en")  # ty: ignore[invalid-argument-type]


# ---- content ---------------------------------------------------------------


def test_language_folder_sets_lang_collection_and_template(tmp_path):
    pages = pages_of(tmp_path, TREE | {"templates/team.html": "x"})
    page = pages[ANN_CS]
    assert (page.lang, page.collection, page.template) == ("cs", "team", "team.html")
    assert (pages["cs/"].lang, pages["cs/"].collection) == ("cs", "")
    assert pages[ANN].lang == "en"


def test_frontmatter_lang_wins(tmp_path):
    files = TREE | {"content/cs/about.md": "---\nlang: cs-CZ\n---\nx"}
    pages = pages_of(tmp_path, files)
    assert pages["cs/about/"].lang == "cs-CZ"
    assert dict(pages["about/"].alternates) == {
        "en": "about/",
        "cs-CZ": "cs/about/",
        "x-default": "about/",
    }


def test_untitled_language_home_is_named_after_the_site(tmp_path):
    assert pages_of(tmp_path, {"content/cs/index.md": "x"})["cs/"].title == "T"


def test_without_languages_the_folder_is_a_plain_collection(tmp_path):
    pages = pages_of(tmp_path, TREE, languages=())
    assert pages["cs/team/ann/"].collection == "cs"
    assert pages["cs/team/ann/"].lang == "en"
    assert alternates_of(pages) == {}


def test_folder_slugs_nest(tmp_path):
    files = {
        "content/a.md": "---\nslug: renamed\n---\nx",
        "content/a/b/c.md": "x",
        "content/cs/a.md": "---\nslug: x\n---\nx",
        "content/cs/a/b.md": "---\nslug: y\n---\nx",
        "content/cs/a/b/c.md": "---\nslug: z\n---\nx",
        "content/cs/a/b/d.md": "x",
    }
    assert sorted(pages_of(tmp_path, files)) == [
        "a/b/c/", "cs/x/", "cs/x/y/", "cs/x/y/d/", "cs/x/y/z/", "renamed/",
    ]  # fmt: skip


def test_index_slug_names_a_language_folder(tmp_path):
    files = {
        "content/blog/index.md": "x",
        "content/blog/one.md": "x",
        "content/cs/blog/index.md": "---\nslug: zapisky\n---\nx",
        "content/cs/blog/one.md": "x",
    }
    pages = pages_of(tmp_path, files)
    assert sorted(pages) == ["blog/", "blog/one/", "cs/zapisky/", "cs/zapisky/one/"]
    assert pages["blog/"].alternates["cs"] == "cs/zapisky/"


@pytest.mark.parametrize("name", ["content/cs/index.md", "content/blog/index.md"])
def test_other_indexes_still_refuse_a_slug(tmp_path, name):
    with pytest.raises(ContentError, match=r"not allowed on an index\.md"):
        pages_of(tmp_path, {name: "---\nslug: x\n---\nx"})


def test_draft_folder_page_still_names_the_folder(tmp_path):
    files = TREE | {"content/cs/team.md": "---\nslug: lide\ndraft: true\n---\nx"}
    pages = pages_of(tmp_path, files)
    assert ANN_CS in pages
    assert TEAM_CS not in pages
    assert dict(pages["team/"].alternates) == {}


@pytest.mark.parametrize(
    "extra",
    [
        {"content/cs/lide/ann.md": "x"},
        {"content/cs/lide.md": "x"},
        {"content/cs/team/index.md": "x"},
    ],
)
def test_renamed_folder_clashes_raise(tmp_path, extra):
    with pytest.raises(ContentError, match="both produce url"):
        pages_of(tmp_path, TREE | extra)


def test_bad_folder_slug_names_the_file(tmp_path):
    files = TREE | {"content/cs/team.md": "---\nslug: a/b\n---\nx"}
    with pytest.raises(ContentError, match=r"content/cs/team\.md.*single path segment"):
        pages_of(tmp_path, files)


# ---- alternates ------------------------------------------------------------


def test_same_path_pages_are_paired(tmp_path):
    ann = {"en": ANN, "cs": ANN_CS, "x-default": ANN}
    team = {"en": "team/", "cs": TEAM_CS, "x-default": "team/"}
    home = {"en": "", "cs": "cs/", "x-default": ""}
    assert alternates_of(pages_of(tmp_path, TREE)) == {
        "": home, "cs/": home, "team/": team, TEAM_CS: team, ANN: ann, ANN_CS: ann,
    }  # fmt: skip


@pytest.mark.parametrize("flag", ["draft", "noindex"])
def test_hidden_pages_join_no_hreflang_set(tmp_path, flag):
    files = TREE | {"content/cs/team/ann.md": f"---\n{flag}: true\n---\nx"}
    pages = alternates_of(pages_of(tmp_path, files))
    assert ANN not in pages
    assert ANN_CS not in pages


def test_no_x_default_without_the_default_language(tmp_path):
    files = {"content/cs/a.md": "x", "content/de/a.md": "x"}
    pages = pages_of(tmp_path, files, languages=("en", "cs", "de"))
    assert dict(pages["cs/a/"].alternates) == {"cs": "cs/a/", "de": "de/a/"}


def test_explicit_alternates_win_and_stay_reciprocal(tmp_path):
    files = {
        "content/a.md": "---\nalternates:\n  cs: /cs/jinak/\n---\nx",
        "content/cs/a.md": "x",
        "content/cs/jinak.md": "x",
        "content/b.md": "---\nalternates: {}\n---\nx",
        "content/cs/b.md": "x",
    }
    assert alternates_of(pages_of(tmp_path, files)) == {
        "a/": {"en": "a/", "cs": "/cs/jinak/", "x-default": "a/"},
        "cs/jinak/": {"en": "a/", "cs": "cs/jinak/", "x-default": "a/"},
    }


def test_two_files_of_one_language_do_not_share_a_set(tmp_path):
    files = {
        "content/a.md": "---\nlang: cs\n---\nx",
        "content/cs/a.md": "x",
        "content/de/a.md": "x",
    }
    pages = pages_of(tmp_path, files, languages=("en", "cs", "de"))
    pair = {"cs": "cs/a/", "de": "de/a/"}
    assert alternates_of(pages) == {"cs/a/": pair, "de/a/": pair}


def hreflangs(html: str) -> list[tuple[str, str]]:
    return re.findall(r'<link rel="alternate" hreflang="(.+?)" href="(.+?)">', html)


def test_head_and_sitemap_emit_the_same_set(tmp_path):
    out = built(tmp_path, TREE, base_path=PREFIX)
    want = [
        ("cs", f"{BASE}{PREFIX}{ANN_CS}"),
        ("en", f"{BASE}{PREFIX}{ANN}"),
        ("x-default", f"{BASE}{PREFIX}{ANN}"),
    ]
    root = ET.parse(out / "sitemap.xml").getroot()  # noqa: S314 -- our own file
    listed = {
        entry[0].text: [(e.get("hreflang"), e.get("href")) for e in entry[1:]]
        for entry in root
    }
    for url in (ANN, ANN_CS):
        html = (out / url / "index.html").read_text(encoding="utf-8")
        assert hreflangs(html) == want
        assert listed[f"{BASE}{PREFIX}{url}"] == want
    assert listed[f"{BASE}{PREFIX}about/"] == []


# ---- url() -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("call", "on_cs", "on_en"),
    [
        ("url('team/ann/')", "/cs/lide/ann/", "/team/ann/"),
        ("url('/team/ann')", "/cs/lide/ann/", "/team/ann"),
        ("url('team/index.html')", "/cs/lide/", "/team/index.html"),
        ("url('team/') + '#x'", "/cs/lide/#x", "/team/#x"),
        ("url('team/?a=b/c#d')", "/cs/lide/?a=b/c#d", "/team/?a=b/c#d"),
        ("url('')", "/cs/", "/"),
        ("url('about/')", "/about/", "/about/"),
        ("url('cs/lide/')", "/cs/lide/", "/cs/lide/"),
        ("url('team/', lang='en')", "/team/", "/team/"),
        ("url('team/', lang='cs')", "/cs/lide/", "/cs/lide/"),
        ("url('about/', lang='cs')", "/about/", "/about/"),
        ("url('', lang='en')", "/", "/"),
        ("url('', lang='cs')", "/cs/", "/cs/"),
        ("url(page.url)", "/cs/lide/ann/", "/team/ann/"),
        ("url('team/ann.png')", "/team/ann.png", "/team/ann.png"),
        ("url('https://a.b/team/')", "https://a.b/team/", "https://a.b/team/"),
        ("url('#team/')", "#team/", "#team/"),
        ("translation('en')", "/team/ann/", "/team/ann/"),
        ("translation('cs')", "/cs/lide/ann/", "/cs/lide/ann/"),
    ],
)
def test_url_follows_the_language(tmp_path, call, on_cs, on_en):
    out = built(tmp_path, TREE | {"templates/page.html": f"{{{{ {call} }}}}"})
    assert (out / ANN_CS / "index.html").read_text(encoding="utf-8") == on_cs
    assert (out / ANN / "index.html").read_text(encoding="utf-8") == on_en


def test_url_keeps_base_path_and_hashes_assets(tmp_path):
    html = rendered(
        tmp_path,
        "{{ url('team/') }} {{ url('s.css') }}",
        ANN_CS,
        base_path=PREFIX,
        files={"static/s.css": "x"},
    )
    assert re.fullmatch(rf"{PREFIX}{TEAM_CS} {PREFIX}s\.\w{{10}}\.css", html)


def test_url_with_relative_links(tmp_path):
    template = "{{ url('team/') }} {{ url('about/') }} {{ translation('en') }}"
    html = rendered(tmp_path, template, ANN_CS, relative_links=True)
    assert html == "../ ../../../about/ ../../../team/ann/"


SWITCH = "{{ translation('%s') or url('', lang='%s') }}"


def test_language_switch_falls_back_to_the_home(tmp_path):
    to_cs = SWITCH % ("cs", "cs")
    files = TREE | {"templates/page.html": to_cs, "templates/404.html": to_cs}
    out = built(tmp_path, files, relative_links=True)
    assert (out / "about/index.html").read_text(encoding="utf-8") == "../cs/"
    assert (out / "404.html").read_text(encoding="utf-8") == "/cs/"


def test_noindex_translation_is_still_linked(tmp_path):
    files = {"content/cs/team/ann.md": "---\nnoindex: true\n---\nx"}
    html = rendered(tmp_path, "{{ translation('cs') }}", ANN, files=files)
    assert html == "/cs/lide/ann/"


def test_macros_imported_without_context_follow_the_page(tmp_path):
    macro = (
        "{% macro link(p) %}{{ url(p) }} {{ collections.team | length }}{% endmacro %}"
    )
    out = built(
        tmp_path,
        TREE
        | {
            "templates/m.html": macro,
            "templates/page.html": "{% from 'm.html' import link %}{{ link('team/') }}",
        },
    )
    assert (out / ANN_CS / "index.html").read_text(encoding="utf-8") == "/cs/lide/ 1"
    assert (out / ANN / "index.html").read_text(encoding="utf-8") == "/team/ 2"


@pytest.mark.parametrize("call", ["url('', lang='de')", "translation('de')"])
def test_unknown_language_in_a_template(tmp_path, call):
    with pytest.raises(RenderError, match="unknown language 'de'"):
        rendered(tmp_path, f"{{{{ {call} }}}}", "")


def test_url_lang_without_languages(tmp_path):
    files = {"content/index.md": "x", "templates/page.html": "{{ url('a/', 'en') }}"}
    out = built(tmp_path, files, languages=())
    assert (out / "index.html").read_text(encoding="utf-8") == "/a/"


# ---- collections, head, feeds, llms ----------------------------------------


def test_collections_hold_the_language_of_the_page(tmp_path):
    files = {
        "content/news/one.md": "# One",
        "content/cs/team/index.md": "x",
        "content/cs/team.md": "---\ndraft: true\n---\nx",
    }
    template = (
        "{% for p in collections.team %}{{ p.title }} {% endfor %}"
        "{{ collections.news | length }}"
    )
    assert rendered(tmp_path, template, "cs", files=files) == "Anna 0"
    assert rendered(tmp_path, template, "", files=files) == "Ann Bob 1"


def test_language_home_title_is_the_site_title(tmp_path):
    out = built(tmp_path, TREE)
    assert "<title>T</title>" in (out / "cs/index.html").read_text(encoding="utf-8")
    assert "<title>Lidé | T</title>" in (out / TEAM_CS / "index.html").read_text(
        encoding="utf-8"
    )


BLOG = TREE | {
    "content/blog/one.md": "---\ndate: 2026-01-01\n---\n# One",
    "content/cs/blog/one.md": "---\ndate: 2026-01-01\n---\n# Jedna",
}


@pytest.mark.parametrize("name", ["blog/feed.xml", "llms.txt", "llms-full.txt"])
def test_feeds_and_llms_lists_cover_the_default_language(tmp_path, name):
    out = built(tmp_path, BLOG, feeds=("blog",), llms=True)
    text = (out / name).read_text(encoding="utf-8")
    assert f"{BASE}/blog/one/" in text
    assert f"{BASE}/cs/" not in text
    assert (out / "cs/blog/one/index.md").is_file()


def test_only_default_language_pages_link_the_feed(tmp_path):
    out = built(tmp_path, BLOG, feeds=("blog",))
    linking = {
        p.parent.relative_to(out).as_posix()
        for p in out.rglob("index.html")
        if "application/atom+xml" in p.read_text(encoding="utf-8")
    }
    assert linking == {".", "blog/one"}


# ---- app and Python API ----------------------------------------------------

APP = """
import deedum


class Site(deedum.App):
    def load_pages(self):
        return [
            *super().load_pages(),
            self.page("tools/saw/", title="Saw"),
            self.page("cs/tools/saw/", title="Pila"),
            self.page("tools/axe/", title="Axe"),
            self.page("cs/sekera/", title="Sekera", alternates={"en": "tools/axe/"}),
        ]
"""


@pytest.mark.parametrize(
    ("en", "cs"), [("tools/saw/", "cs/tools/saw/"), ("tools/axe/", "cs/sekera/")]
)
def test_generated_pages_pair_by_address_or_alternates(tmp_path, en, cs):
    link = f"{{{{ url('{en}') }}}}"
    template = f"{{{{ page.lang }}}} {link} {{{{ page.alternates | dictsort }}}}"
    files = TREE | {"site.py": APP, "templates/page.html": template}
    out = built(tmp_path, files, app="site:Site")
    english = (out / en / "index.html").read_text(encoding="utf-8")
    czech = (out / cs / "index.html").read_text(encoding="utf-8")
    assert english.startswith(f"en /{en} ")
    assert czech.startswith(f"cs /{cs} ")
    assert english.split(" ", 2)[2] == czech.split(" ", 2)[2]
    assert "x-default" in english


def test_app_may_not_replace_translation(tmp_path):
    source = (
        "import deedum\n\n\nclass Site(deedum.App):\n"
        "    def globals(self):\n        return {'translation': 1}\n"
    )
    with pytest.raises(DeedumError, match="translation is a built-in global"):
        built(tmp_path, TREE | {"site.py": source}, app="site:Site")
    assert built(tmp_path, TREE, app="site:Site", languages=()).is_dir()


def test_python_api(tmp_path):
    site = make_site(tmp_path, TREE | {"templates/x.html": "{{ url('team/') }}"})
    pages = load_pages(site)
    groups = deedum.build_collections(pages)
    builder = deedum.Builder(site, tmp_path / "out", collections=groups, pages=pages)
    target = builder.render("x.html", "cs/extra/")
    assert target.read_text(encoding="utf-8") == "/cs/lide/"


# ---- check, links ----------------------------------------------------------

LINKED = {
    "templates/page.html": (
        "{% extends 'builtin/page.html' %}{% block nav %}<nav>"
        "{% for code in site.languages if code != page.lang %}"
        "<a href=\"{{ translation(code) or url('', lang=code) }}\">{{ code }}</a>"
        "{% endfor %}</nav>{% endblock %}"
    ),
    "content/index.md": "[about](/about/) [team](/team/)",
    "content/about.md": "[home](/)",
    "content/team.md": "[ann](/team/ann/) [bob](/team/bob/)",
    "content/team/ann.md": "[up](/team/)",
    "content/team/bob.md": "[up](/team/)",
    "content/cs/index.md": "# Domů\n\nNikam.",
    "content/cs/team/ann.md": "[nahoru](/cs/lide/)",
}


def test_check_and_links_on_a_language_site(tmp_path):
    out = built(tmp_path, TREE | LINKED)
    assert check_folder(out).errors == 0
    graph = link_graph(out, languages=("en", "cs"))
    assert graph.pages["cs/index.html"].depth == 0
    # Only the switch leads to the Czech team page: a Czech reader never finds it.
    assert [(f.page, f.detail) for f in graph.findings] == [
        (f"/{TEAM_CS}", "dead end: the page body links to no other page"),
        (f"/{TEAM_CS}", "unreachable: not linked from home"),
        (f"/{ANN_CS}", "unreachable: not linked from home"),
    ]


def test_links_command_reads_languages_from_the_config(tmp_path):
    site = make_site(tmp_path, TREE | LINKED)
    config = site.root / "deedum.toml"
    config.write_text(
        f'title = "T"\nbase_url = "{BASE}"\nlanguages = ["en", "cs"]\n',
        encoding="utf-8",
    )
    runner = CliRunner()
    assert runner.invoke(cli, ["build", "--config", str(config)]).exit_code == 0
    result = runner.invoke(cli, ["links", "--config", str(config)])
    assert f"warning /{TEAM_CS}: unreachable" in result.output
