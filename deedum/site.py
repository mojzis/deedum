"""The Site: validated configuration plus the URL model (decision 0003)."""

from __future__ import annotations

import datetime as dt
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from markupsafe import Markup

from deedum.errors import ConfigError

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_TWITTER = re.compile(r"^@?\w+$")
_COLOR = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_FEED_NAME = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]*$")


def normalise_base_url(value: str, source: str) -> str:
    """Return ``scheme://host[:port]`` without a trailing slash, or raise.

    ``source`` names where the value came from and prefixes the error message.
    """
    try:
        parts = urlsplit(value)
        port = parts.port  # noqa: F841 -- accessing it validates the port
    except ValueError as err:
        msg = f"{source}: invalid base_url {value!r} ({err})"
        raise ConfigError(msg) from err
    if parts.scheme not in ("http", "https") or not parts.hostname:
        msg = f"{source}: base_url {value!r} must be http(s)://host[:port]"
        raise ConfigError(msg, hint="example: https://mojzis.github.io")
    if "@" in parts.netloc or parts.netloc.endswith(":"):
        msg = f"{source}: base_url {value!r} must not have userinfo or an empty port"
        raise ConfigError(msg, hint="use https://host or https://host:port")
    if parts.path.strip("/") or parts.query or parts.fragment:
        msg = f"{source}: base_url {value!r} must not have a path, query or fragment"
        raise ConfigError(
            msg, hint="put the path in base_path, e.g. base_path = '/aesop/'"
        )
    return f"{parts.scheme}://{parts.netloc}"


def normalise_base_path(value: str) -> str:
    """One leading and one trailing slash, runs of slashes collapsed."""
    inner = "/".join(seg for seg in value.split("/") if seg)
    return f"/{inner}/" if inner else "/"


def normalise_twitter(value: str, source: str) -> str:
    """Return the handle with a leading ``@`` (empty stays empty)."""
    value = value.strip()
    if not value:
        return ""
    if not _TWITTER.match(value):
        msg = f"{source}: twitter handle {value!r} must be letters, digits or _"
        raise ConfigError(msg)
    return value if value.startswith("@") else f"@{value}"


def check_languages(languages: tuple[str, ...], lang: str, source: str) -> None:
    """Raise unless ``languages`` are distinct language codes that include ``lang``.

    ``source`` names where the value came from and prefixes the error message.
    """
    seen: set[str] = set()
    for code in languages:
        if not isinstance(code, str) or not _LANGUAGE.fullmatch(code):
            msg = f"{source}: {code!r} is not a language code"
            raise ConfigError(msg, hint="examples: 'en', 'cs', 'pt-BR'")
        if code.lower() in seen:
            msg = f"{source}: {code!r} is listed twice"
            raise ConfigError(msg)
        seen.add(code.lower())
    if languages and lang not in languages:
        msg = f"{source}: the default language {lang!r} is not in the list"
        raise ConfigError(msg, hint=f"add {lang!r}, or set `lang` to one of the list")


def _split_suffix(path: str) -> tuple[str, str]:
    """Split ``path`` into the path proper and its ``?query#fragment`` tail."""
    cut = min(
        (i for i in (path.find("?"), path.find("#")) if i >= 0), default=len(path)
    )
    return path[:cut], path[cut:]


@dataclass(frozen=True)
class Site:
    """Site configuration. Folder names are relative to ``root``."""

    title: str
    base_url: str
    description: str = ""
    base_path: str = "/"
    lang: str = "en"
    languages: tuple[str, ...] = ()
    author: str = ""
    image: str = ""
    favicon: str = ""
    twitter: str = ""
    analytics: str = ""
    head_extra: str = ""
    relative_links: bool = False
    feeds: tuple[str, ...] = ()
    llms: bool = False
    allow_tracked_out: bool = False
    hash_assets: bool = True
    robots_extra_sitemaps: tuple[str, ...] = ()
    content: str = "content"
    templates: str = "templates"
    static: str = "static"
    data: str = "data"
    out: str = "_site"
    app: str = ""
    theme_color: str = "#ffffff"
    root: Path = Path()

    def __post_init__(self) -> None:
        """Normalise and validate the fields whose format matters."""
        for name in ("base_url", "base_path", "twitter"):
            value = getattr(self, name)
            if not isinstance(value, str):
                msg = f"Site({name}) must be a string, got {type(value).__name__}"
                raise ConfigError(msg)
        set_ = object.__setattr__
        set_(self, "base_url", normalise_base_url(self.base_url, "Site(base_url)"))
        set_(self, "base_path", normalise_base_path(self.base_path))
        set_(self, "twitter", normalise_twitter(self.twitter, "Site(twitter)"))
        for name in ("feeds", "languages", "robots_extra_sitemaps"):
            if isinstance(getattr(self, name), str):
                msg = f"Site({name}) must be a list of strings, not a bare string"
                raise ConfigError(msg, hint=f"use {name} = ['...'] (a list)")
        set_(self, "feeds", tuple(self.feeds))
        set_(self, "languages", tuple(self.languages))
        check_languages(self.languages, self.lang, "Site(languages)")
        _check_feeds_and_color(self)
        set_(self, "robots_extra_sitemaps", tuple(self.robots_extra_sitemaps))

    def language_at(self, path: str) -> str:
        """The language whose folder holds ``path`` (a content path or an address)."""
        first = path.lstrip("/").partition("/")[0]
        return first if first in self.languages else self.lang

    def below_language(self, path: str) -> str:
        """``path`` without its language folder, if it is in one."""
        lang = self.language_at(path)
        return path if lang == self.lang else path.lstrip("/").partition("/")[2]

    def language_of(self, page: Page) -> str:
        """The configured language ``page`` belongs to.

        Its own ``lang`` when that is one of ``languages``, else (``cs-CZ`` in the
        ``cs`` folder) the language of its address.
        """
        return page.lang if page.lang in self.languages else self.language_at(page.url)

    def home(self, lang: str) -> str:
        """The address of the home page in ``lang``."""
        return "" if lang == self.lang else f"{lang}/"

    def is_home(self, url: str) -> bool:
        """Whether ``url`` is the site's home page or that of one of its languages."""
        return url == self.home(self.language_at(url))

    def _root_relative(self, path: str) -> str:
        body, suffix = _split_suffix(path)
        return f"{self.base_path}{body.lstrip('/')}{suffix}"

    def url(self, path: str, *, current: str | None = None) -> str:
        """Link to ``path``: root-relative, or page-relative from ``current``.

        ``current`` is the rendered page's site-relative URL (``""`` for home).
        """
        if _is_external(path):
            return path
        if not self.relative_links or current is None:
            return self._root_relative(path)
        body, suffix = _split_suffix(path)
        body = body.lstrip("/")
        here = current.rpartition("/")[0]
        # Anchor both at "/" so relpath never consults the working directory.
        rel = posixpath.relpath(f"/{body}", f"/{here}")
        if body == "" or body.endswith("/"):
            rel = "./" if rel == "." else f"{rel}/"
        return rel + suffix

    def absolute(self, path: str) -> str:
        """Full URL for ``path``, always absolute."""
        if _is_external(path):
            return path
        return self.base_url + self._root_relative(path)


def _check_feeds_and_color(site: Site) -> None:
    """Feed names become folder names and the colour lands in a manifest."""
    for name in site.feeds:
        if not isinstance(name, str) or not _FEED_NAME.fullmatch(name):
            msg = (
                f"Site(feeds) has the invalid name {name!r}: use one folder name "
                "of letters, digits, '-', '_' and '.', not starting with '.'"
            )
            raise ConfigError(msg)
        if name == "CNAME":
            msg = "Site(feeds) must not use the name 'CNAME': it is a reserved file"
            raise ConfigError(msg)
    if not isinstance(site.theme_color, str) or not _COLOR.fullmatch(site.theme_color):
        msg = f"Site(theme_color) {site.theme_color!r} must be #rgb or #rrggbb"
        raise ConfigError(msg, hint="example: theme_color = '#1a73e8'")


def _is_external(path: str) -> bool:
    return bool(_SCHEME.match(path)) or path.startswith(("//", "#"))


@dataclass(frozen=True)
class Page:
    """One page of the site. Unknown frontmatter keys read as attributes."""

    url: str
    output: str
    title: str
    description: str
    body: Markup
    source: str
    template: str
    date: dt.date | None = None
    updated: dt.date | None = None
    collection: str = ""
    image: str = ""
    noindex: bool = False
    lang: str = "en"
    alternates: Mapping[str, str] = field(default_factory=dict, compare=False)
    meta: Mapping[str, Any] = field(default_factory=dict, compare=False)
    source_path: Path | None = None

    def __getattr__(self, name: str) -> Any:
        """Fall back to ``meta`` so a template's ``page.tags`` works."""
        # Private names (copy/pickle probes) must not touch ``meta``: no recursion.
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self.meta[name]
        except KeyError:
            msg = f"page {self.url!r} has no attribute or frontmatter key {name!r}"
            raise AttributeError(msg) from None
