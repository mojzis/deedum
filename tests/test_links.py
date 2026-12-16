from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from deedum import ConfigError
from deedum.cli import app
from deedum.links import BODY, NAV, link_graph

DEMO = "/demo/"
HOME = "/"
BLOG = "/blog/"
POST = "/blog/post/"
MORE = "/blog/post/more/"
HIDDEN = "/hidden/"

NAV_BAR = '<nav><a href="/">Home</a> <a href="/about/">About</a></nav>'


def page(body: str = "", title: str = "T", head: str = "") -> str:
    return (
        f"<!doctype html><html><head><title>{title}</title>{head}</head>"
        f"<body>{NAV_BAR}<main>{body}</main><footer>"
        '<a href="/contact/">Contact</a></footer></body></html>'
    )


def put(folder: Path, rel: str, text: str) -> None:
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """Home links to blog in the body; blog to a post; about and contact only by nav."""
    put(tmp_path, "index.html", page('<a href="blog/">Blog</a>', title="Home"))
    put(tmp_path, "about/index.html", page('<a href="../blog/">Blog</a>'))
    put(tmp_path, "contact/index.html", page("<p>Write to us.</p>"))
    put(tmp_path, "blog/index.html", page('<a href="post/index.html">A post</a>'))
    put(tmp_path, "blog/post/index.html", page('<a href="/blog/#top">Back</a>'))
    put(tmp_path, "404.html", page('<a href="/lost/">x</a>'))
    return tmp_path


def put_all(folder: Path, rels: list[str]) -> None:
    for rel in rels:
        put(folder, rel, "<p>x</p>")


def details(folder: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for f in link_graph(folder).findings:
        found.setdefault(f.page, []).append(f.detail.split(":")[0])
    return found


def test_links_are_split_into_body_and_nav(site):
    pages = link_graph(site).pages
    assert pages["about/index.html"].sources(NAV) == [  # its own nav link dropped
        "blog/index.html",
        "blog/post/index.html",
        "contact/index.html",
        "index.html",
    ]
    assert pages["blog/index.html"].sources(BODY) == [
        "about/index.html",
        "blog/post/index.html",
        "index.html",
    ]
    assert pages["blog/index.html"].sources(NAV) == []
    assert pages["contact/index.html"].sources(BODY) == []


def test_404_is_left_out_and_urls_use_the_base_path(site):
    graph = link_graph(site, DEMO)
    assert "404.html" not in graph.pages
    assert graph.pages["blog/post/index.html"].url == "/demo/blog/post/"
    assert graph.pages["index.html"].url == "/demo/"


def test_depth_counts_clicks_from_home_over_any_link(site):
    pages = link_graph(site).pages
    assert [pages[f].depth for f in ("index.html", "about/index.html")] == [0, 1]
    assert pages["blog/post/index.html"].depth == 2


def test_findings(site):
    put(site, "lost/index.html", page('<a href="/">Home</a>'))
    put(site, "island/a/index.html", '<a href="../b/">b</a>')
    put(site, "island/b/index.html", '<a href="../a/">a</a>')
    assert details(site) == {
        "/contact/": ["dead end"],
        "/island/a/": ["unreachable"],
        "/island/b/": ["unreachable"],
        "/lost/": ["orphan"],
    }


def test_deep_pages_and_max_depth(site):
    put(site, "blog/post/more/index.html", page('<a href="/">Home</a>'))
    put(site, "blog/post/index.html", page('<a href="more/">More</a>'))
    found = link_graph(site, max_depth=2).findings
    assert [(f.page, f.detail) for f in found if f.detail.startswith("deep")] == [
        (MORE, "deep: 3 clicks from home (more than 2)")
    ]
    assert not [f for f in link_graph(site).findings if f.detail.startswith("deep")]


def test_noindex_pages_are_never_flagged(site):
    robots = '<meta name="robots" content="noindex">'
    put(site, "hidden/index.html", page(head=robots))
    graph = link_graph(site)
    assert graph.pages["hidden/index.html"].noindex
    assert HIDDEN not in details(site)


def test_header_and_footer_inside_main_are_body(tmp_path):
    put(
        tmp_path,
        "index.html",
        "<header><a href='a/'>a</a></header><main><article><header>"
        "<a href='b/'>b</a></header></article></main>"
        "<div role='navigation'><a href='c/'>c</a></div>",
    )
    put_all(tmp_path, ["a/index.html", "b/index.html", "c/index.html"])
    home = link_graph(tmp_path).pages["index.html"]
    assert home.targets(BODY) == ["b/index.html"]
    assert home.targets(NAV) == ["a/index.html", "c/index.html"]


def test_files_external_and_broken_links_are_not_edges(tmp_path):
    put(
        tmp_path,
        "index.html",
        '<a href="doc.pdf">pdf</a><a href="https://e.test/">x</a>'
        '<a href="mailto:a@e.test">m</a><a href="missing/">gone</a><a>no href</a>',
    )
    (tmp_path / "doc.pdf").write_bytes(b"%PDF")
    assert link_graph(tmp_path).links == []


def test_no_home_means_everything_is_unreachable(tmp_path):
    put(tmp_path, "a/index.html", '<a href="../b/">b</a>')
    put(tmp_path, "b/index.html", '<a href="../a/">a</a>')
    graph = link_graph(tmp_path)
    assert graph.home is None
    assert {f.detail for f in graph.findings} == {"unreachable: not linked from home"}


def test_missing_folder_is_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match="not an existing folder"):
        link_graph(tmp_path / "nope")


def test_json(site):
    data = link_graph(site).to_json()
    post = next(p for p in data["pages"] if p["url"] == POST)
    assert (data["home"], post["in_body"]) == (HOME, [BLOG])
    assert {"from": HOME, "to": BLOG, "kind": BODY} in data["links"]


def test_html_embeds_the_data_safely(site):
    put(site, "x/index.html", page(title="</script><script>alert(1)</script>"))
    html = link_graph(site).to_html()
    assert "/*DATA*/null" not in html
    assert "</script><script>alert" not in html


def test_cli_table(site):
    out = CliRunner().invoke(app, ["links", str(site)])
    assert out.exit_code == 0, out.output
    lines = out.output.splitlines()
    assert lines[0].split()[:3] == ["page", "depth", "in"]
    assert "warning /contact/: dead end" in out.output
    assert lines[-1].endswith("1 warnings")


def test_cli_strict_exits_1_on_warnings(site):
    assert CliRunner().invoke(app, ["links", str(site), "--strict"]).exit_code == 1


def test_cli_json_and_html(site, tmp_path_factory):
    drawing = tmp_path_factory.mktemp("g") / "graph.html"
    out = CliRunner().invoke(
        app, ["links", str(site), "--json", "--html", str(drawing)]
    )
    assert json.loads(out.output)["home"] == HOME
    assert drawing.read_text(encoding="utf-8").startswith("<!doctype html>")
