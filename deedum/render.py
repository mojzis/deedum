"""Jinja environment, page rendering and the built-in head (decision 0005)."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from pathlib import Path
from typing import Any, NoReturn

import jinja2
from jinja2.runtime import Context
from markupsafe import Markup
from PIL import Image

from deedum.assets import AssetNames
from deedum.components import Attrs, Library, Scope, active, no_cycle, render_tokens
from deedum.content import Slide, split_slides
from deedum.errors import DeedumError, RenderError
from deedum.site import Page, Site, _is_external, _split_suffix
from deedum.templating import builtin_loader, render_error, template_loader

_HEAD = "deedum/head.html"
_FAVICON_LINKS = "deedum/favicon_links.html"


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
    """Jinja's environment, except that ``Attrs`` has keys and no methods."""

    def getattr(self, obj: Any, attribute: str) -> Any:
        """``obj.attribute`` in a template."""
        if isinstance(obj, Attrs):
            return self._attr(obj, attribute)
        return super().getattr(obj, attribute)

    def getitem(self, obj: Any, argument: Any) -> Any:
        """``obj[argument]``, which Jinja falls back from to the Python attribute."""
        if isinstance(obj, Attrs):
            return self._attr(obj, argument)
        return super().getitem(obj, argument)

    def _attr(self, attrs: Attrs, name: Any) -> Any:
        if name in attrs:
            return attrs[name]
        return self.undefined(f"the tag has no attribute {name!r}", attrs, name)


def _fail(message: object) -> NoReturn:
    """``fail(message)`` in a template: stop the build with ``message``."""
    raise DeedumError(str(message))


def _build_env(
    site: Site,
    loader: jinja2.BaseLoader,
    collections: dict[str, Any] | None,
    data: dict[str, Any] | None,
    now: dt.datetime | None,
) -> jinja2.Environment:
    env = _Environment(
        loader=loader,
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )

    assets = AssetNames(site.root / site.static) if site.hash_assets else None

    @jinja2.pass_context
    def url(ctx: Context, path: str) -> str:
        if assets is not None:
            path = assets.rewrite(path)
        page = ctx.get("page")
        # The 404 page is served at any depth: links must not be page-relative.
        if page is None or page.output == "404.html":
            return site.url(path)
        return site.url(path, current=page.url)

    globals_: dict[str, Any] = {
        "site": site,
        "url": url,
        "absolute": site.absolute,
        "collections": {} if collections is None else collections,
        "data": {} if data is None else data,
        "now": now if now is not None else dt.datetime.now(dt.UTC),
        "image_size": _image_sizer(site),
        "fail": _fail,
        # Trusted config, the one raw-HTML wrap besides the markdown body.
        "head_extra": Markup(site.head_extra),  # noqa: S704 -- trusted site config
    }
    env.globals.update(globals_)
    library = Library(loader)

    def slides(page: Page) -> list[Slide]:
        # Not the file: a deck may have none, or its source may have been replaced.
        scope = Scope(library, f"source of page {page.url!r}", page.url)
        with no_cycle(env, page, "slides"):
            return split_slides(
                page.source, scope, lambda tokens: render_tokens(tokens, page, env)
            )

    env.filters["slides"] = slides
    return env


def make_env(
    site: Site,
    *,
    collections: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    now: dt.datetime | None = None,
) -> jinja2.Environment:
    """Environment: target templates, then built-ins, then ``builtin/`` prefix."""
    return _build_env(site, template_loader(site), collections, data, now)


def render_page(
    env: jinja2.Environment,
    page: Page,
    *,
    template: str | None = None,
    **context: Any,
) -> str:
    """Render ``template`` (default: the page's own) with ``page`` in context."""
    name = template or page.template
    try:
        with active(env):
            return env.get_template(name).render(page=page, **context)
    except RenderError:
        raise  # a component of some page, already named
    except Exception as err:
        raise render_error(env, err, repr(name), page.url) from err


def head_tags(site: Site, page: Page) -> Markup:
    """The documented ``<head>`` tags, ignoring any target-site overrides."""
    env = _build_env(site, builtin_loader(), None, None, None)
    html = render_page(env, page, template=_HEAD)
    return Markup(html)  # noqa: S704 -- output of an autoescaped template


def favicon_links(site: Site) -> str:
    """The favicon ``<link>`` tags of the head partial, one per line; may be empty."""
    # Root-relative on purpose: the tags are printed for the user to paste into
    # pages at any depth, so a page-relative href would be wrong.
    site = replace(site, relative_links=False)
    env = _build_env(site, builtin_loader(), None, None, None)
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
