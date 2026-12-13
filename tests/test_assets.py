from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from markupsafe import Markup

from deedum import Builder, ContentError, Page, Site
from deedum.assets import AssetNames, hashed_name
from deedum.config import load_site

BASE = "https://ex.org"
CSS = "body{color:red}"


def css_hash(text: str = CSS) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def put(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_site(tmp_path: Path, **kw) -> Site:
    root = tmp_path / "site"
    root.mkdir(exist_ok=True)
    return Site(title="T", base_url=BASE, root=root, **kw)


def layout(site: Site, href: str) -> None:
    put(
        site.root / "templates/page.html",
        f"<link rel=stylesheet href=\"{{{{ url('{href}') }}}}\">",
    )


def page(url: str, output: str) -> Page:
    return Page(
        url=url,
        output=output,
        title="P",
        description="",
        body=Markup(""),
        source="",
        template="page.html",
    )


def test_hashed_name_keeps_folder_and_extension():
    assert hashed_name("css/a.min.css", b"x") == (
        f"css/a.min.{hashlib.sha256(b'x').hexdigest()[:10]}.css"
    )


def test_build_links_and_writes_hashed_css(tmp_path):
    site = make_site(tmp_path)
    put(site.root / "static/style.css", CSS)
    layout(site, "style.css")
    b = Builder(site, tmp_path / "out")
    html = b.render("page.html", "", page=page("", "index.html")).read_text()
    b.copy_static()
    name = f"style.{css_hash()}.css"
    assert f'href="/{name}"' in html
    assert (b.out / name).read_text() == CSS
    assert (b.out / "style.css").read_text() == CSS


def test_changed_content_changes_name(tmp_path):
    site = make_site(tmp_path)
    put(site.root / "static/app.js", "a()")
    names = AssetNames(site.root / "static")
    first = names.rewrite("app.js")
    put(site.root / "static/app.js", "b()")
    assert AssetNames(site.root / "static").rewrite("app.js") != first


@pytest.mark.parametrize(
    "path",
    [
        "missing.css",
        "img/logo.png",
        "https://cdn.example/x.css",
        "../site/static/style.css",
        "",
        "css/",
    ],
)
def test_rewrite_leaves_other_paths(tmp_path, path):
    site = make_site(tmp_path)
    put(site.root / "static/style.css", CSS)
    put(site.root / "static/img/logo.png")
    assert AssetNames(site.root / "static").rewrite(path) == path


def test_rewrite_keeps_slash_and_query(tmp_path):
    site = make_site(tmp_path)
    put(site.root / "static/style.css", CSS)
    names = AssetNames(site.root / "static")
    # The fragment is joined on its own line: mojzis/zorilla#63.
    tail = "?v=1" + "#x"
    link = "/style.css" + tail  # zorilla: ignore[ZR005] -- a URL path, not a file
    assert names.rewrite(link) == f"/style.{css_hash()}.css{tail}"


def test_symlinked_asset_is_not_hashed(tmp_path):
    site = make_site(tmp_path)
    real = put(tmp_path / "real.css", CSS)
    (site.root / "static").mkdir()
    (site.root / "static/style.css").symlink_to(real)
    assert AssetNames(site.root / "static").rewrite("style.css") == "style.css"


def test_relative_links_point_at_hashed_name(tmp_path):
    site = make_site(tmp_path, relative_links=True)
    put(site.root / "static/style.css", CSS)
    layout(site, "style.css")
    b = Builder(site, tmp_path / "out")
    html = b.render("page.html", "a/b/", page=page("a/b/", "a/b/index.html"))
    assert f'href="../../style.{css_hash()}.css"' in html.read_text()


def test_opt_out(tmp_path):
    site = make_site(tmp_path, hash_assets=False)
    put(site.root / "static/style.css", CSS)
    layout(site, "style.css")
    b = Builder(site, tmp_path / "out")
    html = b.render("page.html", "", page=page("", "index.html")).read_text()
    b.copy_static()
    assert 'href="/style.css"' in html
    assert sorted(p.name for p in b.out.glob("*.css")) == ["style.css"]


def test_config_key(tmp_path):
    put(
        tmp_path / "deedum.toml",
        f'title = "T"\nbase_url = "{BASE}"\nhash_assets = false\n',
    )
    assert load_site(tmp_path).hash_assets is False


def test_hashed_copy_clashes_with_static_file(tmp_path):
    site = make_site(tmp_path)
    put(site.root / "static/style.css", CSS)
    put(site.root / f"static/style.{css_hash()}.css", CSS)
    b = Builder(site, tmp_path / "out")
    with pytest.raises(ContentError, match="hashed copy"):
        b.copy_static()
