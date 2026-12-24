"""Jinja environment, page rendering and the built-in head (decision 0005)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import jinja2
from jinja2.runtime import Context
from markupsafe import Markup
from PIL import Image

from deedum.assets import AssetNames
from deedum.content import split_slides
from deedum.errors import RenderError
from deedum.languages import Translations
from deedum.site import Page, Site, _is_external, _split_suffix

_BUILTIN_DIR = Path(__file__).parent / "templates"
_HEAD = "deedum/head.html"
_FAVICON_LINKS = "deedum/favicon_links.html"


def _builtins() -> jinja2.FileSystemLoader:
    return jinja2.FileSystemLoader(_BUILTIN_DIR)


def _read_size(path: Path) -> tuple[int, int]:
    """Header-only image dimensions. Raises on anything Pillow can't read."""
    with Image.open(path) as img:
        return img.size


def _image_sizer(site: Site) -> Any:
    """``image_size(path)`` for templates: ``(w, h)`` or ``None``, cached."""
    static = (site.root / site.static).resolve()
    cache: dict[str, tuple[int, int] | None] = {}

    def image_size(path: str) -> tuple[int, int] | None:
        if path not in cache:
            cache[path] = _measure(static, path)
        return cache[path]

    return image_size


def _measure(static: Path, path: str) -> tuple[int, int] | None:
    if not path or _is_external(path):
        return None
    path = _split_suffix(path)[0]
    file = (static / path.lstrip("/")).resolve()
    if not file.is_relative_to(static) or not file.is_file():
        return None
    try:
        return _read_size(file)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


class _Environment(jinja2.Environment):
    """``page_globals(page)`` adds globals for the time one page renders.

    As template globals they also reach macros imported without context.
    """

    page_globals: Callable[[Page], dict[str, Any]] | None = None


def _build_env(  # noqa: PLR0913, PLR0917 -- the parts make_env was given
    site: Site,
    loader: jinja2.BaseLoader,
    collections: dict[str, Any] | None,
    data: dict[str, Any] | None,
    now: dt.datetime | None,
    pages: Iterable[Page] = (),
) -> jinja2.Environment:
    env = _Environment(
        loader=loader,
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )

    assets = AssetNames(site.root / site.static) if site.hash_assets else None
    translations = Translations(site, pages)

    def link(page: Page | None, path: str) -> str:
        # The 404 page is served at any depth: links must not be page-relative.
        if page is None or page.output == "404.html":
            return site.url(path)
        return site.url(path, current=page.url)

    @jinja2.pass_context
    def url(ctx: Context, path: str, lang: str | None = None) -> str:
        page = ctx.get("page")
        path = translations.follow(path, page, lang)
        return link(page, path if assets is None else assets.rewrite(path))

    @jinja2.pass_context
    def translation(ctx: Context, lang: str) -> str | None:
        page = ctx.get("page")
        address = translations.translation(page, lang)
        return None if address is None else link(page, address)

    globals_: dict[str, Any] = {
        "site": site,
        "url": url,
        "absolute": site.absolute,
        "collections": {} if collections is None else collections,
        "data": {} if data is None else data,
        "now": now if now is not None else dt.datetime.now(dt.UTC),
        "image_size": _image_sizer(site),
        # Trusted config, the one raw-HTML wrap besides the markdown body.
        "head_extra": Markup(site.head_extra),  # noqa: S704 -- trusted site config
    }
    if site.languages:
        # Per page, so not an environment global: see _Environment.
        everything = globals_.pop("collections")
        by_language = {
            lang: translations.collections(everything, lang) for lang in site.languages
        }
        globals_["translation"] = translation
        env.page_globals = lambda page: {
            "page": page,
            "collections": by_language[site.language_of(page)],
        }
    env.globals.update(globals_)
    env.filters["slides"] = lambda page: split_slides(page.source)
    return env


def make_env(
    site: Site,
    *,
    collections: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    now: dt.datetime | None = None,
    pages: Iterable[Page] = (),
) -> jinja2.Environment:
    """Environment: target templates, then built-ins, then ``builtin/`` prefix.

    ``pages`` is every page of the site; ``url()`` finds translations in it.
    """
    loader = jinja2.ChoiceLoader(
        [
            jinja2.FileSystemLoader(site.root / site.templates),
            _builtins(),
            jinja2.PrefixLoader({"builtin": _builtins()}),
        ]
    )
    return _build_env(site, loader, collections, data, now, pages)


def _location(env: jinja2.Environment, err: BaseException) -> str:
    """Template name and line where Jinja failed, or empty."""
    if isinstance(err, jinja2.TemplateSyntaxError):
        return f"{err.name}, line {err.lineno}" if err.name else f"line {err.lineno}"
    names = {t.filename: t.name for t in (env.cache or {}).values() if t is not None}
    where = ""
    tb = err.__traceback__
    while tb is not None:
        # Jinja rewrites template frames: marked by __jinja_exception__, file = path.
        if "__jinja_exception__" in tb.tb_frame.f_globals:
            file = tb.tb_frame.f_code.co_filename
            where = f"{names.get(file, file)}, line {tb.tb_lineno}"
        tb = tb.tb_next
    return where


def _render_msg(
    env: jinja2.Environment, err: Exception, name: str, page: Page, *, kind: bool
) -> str:
    where = _location(env, err)
    detail = f" ({where})" if where else ""
    what = f"{type(err).__name__}: {err}" if kind else str(err)
    return f"cannot render {name!r} for page {page.url!r}: {what}{detail}"


def render_page(
    env: jinja2.Environment,
    page: Page,
    *,
    template: str | None = None,
    **context: Any,
) -> str:
    """Render ``template`` (default: the page's own) with ``page`` in context."""
    name = template or page.template
    per_page = getattr(env, "page_globals", None)
    extra = {} if per_page is None else per_page(page)
    try:
        found = env.get_template(name)
        found.globals.update(extra)
        try:
            return found.render(page=page, **context)
        finally:  # the template is cached: another page may import it
            for key in extra:
                del found.globals[key]
    except jinja2.TemplateError as err:
        raise RenderError(_render_msg(env, err, name, page, kind=False)) from err
    except Exception as err:
        raise RenderError(_render_msg(env, err, name, page, kind=True)) from err


def head_tags(site: Site, page: Page) -> Markup:
    """The documented ``<head>`` tags, ignoring any target-site overrides."""
    env = _build_env(site, _builtins(), None, None, None)
    html = render_page(env, page, template=_HEAD)
    return Markup(html)  # noqa: S704 -- output of an autoescaped template


def favicon_links(site: Site) -> str:
    """The favicon ``<link>`` tags of the head partial, one per line; may be empty."""
    # Root-relative on purpose: the tags are printed for the user to paste into
    # pages at any depth, so a page-relative href would be wrong.
    site = replace(site, relative_links=False)
    env = _build_env(site, _builtins(), None, None, None)
    page = Page(
        url="",
        output="index.html",
        title=site.title,
        description="",
        body=Markup(""),
        source="",
        template="page.html",
        lang=site.lang,
    )
    return render_page(env, page, template=_FAVICON_LINKS).strip()
