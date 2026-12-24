"""Sites in more than one language: which page translates which (decision 0022).

A file in ``content/<code>/`` translates the file at the same path below
``content/``. Everything here does nothing on a site without ``languages``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from deedum.errors import DeedumError
from deedum.site import Page, Site, _is_external, _split_suffix

X_DEFAULT = "x-default"
_INDEX = "index.html"


class _Paired(dict[str, str]):
    """Alternates deedum filled in, unlike the ones an author wrote."""


def content_path(site: Site, page: Page) -> str:
    """The page's file relative to the content folder, or empty when it has none."""
    root = site.root / site.content
    if page.source_path is None or not page.source_path.is_relative_to(root):
        return ""
    return page.source_path.relative_to(root).as_posix()


def _pair_key(site: Site, page: Page) -> tuple[str, str]:
    """What the translations of one page share: the file path, else the address."""
    if path := content_path(site, page):
        return "file", site.below_language(path)
    return "url", site.below_language(page.url)


def _is_explicit(page: Page) -> bool:
    """Whether the author wrote the page's alternates; an empty map opts out."""
    if isinstance(page.alternates, _Paired):
        return False
    return bool(page.alternates) or "alternates" in page.meta


def _lists(page: Page, url: str) -> bool:
    return url in {path.lstrip("/") for path in page.alternates.values()}


class Translations:
    """The translations of every page, by address, and what templates ask of them."""

    def __init__(self, site: Site, pages: Iterable[Page]) -> None:
        """Index ``pages``; without ``languages`` the index stays empty."""
        self.site = site
        self._pages = {p.url: p for p in pages} if site.languages else {}
        self._table: dict[str, dict[str, str]] = {}
        if self._pages:
            self._pair_by_key()
            self._pair_by_alternates()
            self._add_homes()

    def _pair_by_key(self) -> None:
        site = self.site
        groups: dict[tuple[str, str], list[Page]] = {}
        for page in self._pages.values():
            groups.setdefault(_pair_key(site, page), []).append(page)
        for group in groups.values():
            members: dict[str, str] = {}
            # Frontmatter `lang` can give two files one language: the file in that
            # language's own folder is the translation, the other stands alone.
            for page in sorted(group, key=lambda p: not self._at_home(p)):
                members.setdefault(site.language_of(page), page.url)
            for page in group:
                lang = site.language_of(page)
                own = members[lang] == page.url
                self._table[page.url] = dict(members) if own else {lang: page.url}

    def _at_home(self, page: Page) -> bool:
        where = content_path(self.site, page) or page.url
        return self.site.language_at(where) == self.site.language_of(page)

    def _pair_by_alternates(self) -> None:
        for page in self._pages.values():
            if not _is_explicit(page):
                continue
            own = self.site.language_of(page)
            for path in page.alternates.values():
                url = path.lstrip("/")
                if url in self._pages and (lang := self._language_at(url)) != own:
                    self._table[page.url][lang] = url
                    self._table[url].setdefault(own, page.url)

    def _add_homes(self) -> None:
        """The homes pair with each other however they were made."""
        homes = {
            lang: url
            for lang in self.site.languages
            if (url := self.site.home(lang)) in self._pages
            and self._language_at(url) == lang
        }
        for url in ("", *homes.values()):
            self._table[url] = homes | self._table.get(url, {})

    # ---- hreflang ----------------------------------------------------------

    def alternates(self, page: Page) -> Mapping[str, str]:
        """The full hreflang set of ``page``, itself and ``x-default`` included.

        Empty without a translation. A noindex page neither gets nor joins a set,
        and a page whose author wrote other alternates is not claimed: hreflang
        only counts when both pages name each other.
        """
        default = self.site.lang
        if _is_explicit(page):
            if not page.alternates:
                return page.alternates
            found = {page.lang: page.url, **page.alternates}
            return found | (
                {X_DEFAULT: found[default]}
                if default in found and X_DEFAULT not in found
                else {}
            )
        found = _Paired()
        main: str | None = None
        for lang, url in self._table[page.url].items():
            other = self._pages[url]
            if other.noindex or (_is_explicit(other) and not _lists(other, page.url)):
                continue
            found.setdefault(other.lang, url)
            if lang == default:
                main = url
        if len(found) == 1 or page.url not in found.values():
            return _Paired()
        if main is not None:
            found[X_DEFAULT] = main
        return found

    # ---- templates ---------------------------------------------------------

    def _check(self, lang: str) -> None:
        known = self.site.languages or (self.site.lang,)
        if lang not in known:
            msg = f"unknown language {lang!r}: this site has {', '.join(known)}"
            raise DeedumError(msg, hint="add it to `languages` in the config")

    def _known(self, path: str) -> str | None:
        """The page address ``path`` names, however it is spelled."""
        path = path.lstrip("/")
        for url in (path, f"{path}/", path.removesuffix(_INDEX)):
            if url in self._table:
                return url
        return None

    def _language_at(self, url: str) -> str:
        page = self._pages.get(url)
        return self.site.lang if page is None else self.site.language_of(page)

    def follow(self, path: str, page: Page | None, lang: str | None = None) -> str:
        """``path`` in the language of ``page``, or in ``lang``.

        Without a translation the default language's page is used. Only addresses
        of default-language pages follow the page: one that already names another
        language's page is meant as written, unless ``lang`` is given.
        """
        if lang is not None:
            self._check(lang)
        if not self._table or _is_external(path):
            return path
        body, suffix = _split_suffix(path)
        url = self._known(body)
        if url is None:
            return path
        if lang is None:
            if page is None or self._language_at(url) != self.site.lang:
                return path
            lang = self.site.language_of(page)
        found = self._table[url]
        target = found.get(lang, found.get(self.site.lang, url))
        return path if target == url else target + suffix

    def translation(self, page: Page | None, lang: str) -> str | None:
        """The address of ``page`` in ``lang``, or None when it has none."""
        self._check(lang)
        return None if page is None else self._table.get(page.url, {}).get(lang)

    def collections(self, groups: Mapping[str, Any], lang: str) -> dict[str, Any]:
        """``groups`` with only the pages in ``lang``; every name stays."""
        return {
            name: [p for p in items if self._listed(p, lang)]
            if isinstance(items, (list, tuple))
            else items
            for name, items in groups.items()
        }

    def _listed(self, item: Any, lang: str) -> bool:
        """Drop other languages, and a collection's own index as R9 does."""
        if not isinstance(item, Page):
            return True
        path = content_path(self.site, item)
        index = self.site.below_language(path) == f"{item.collection}/index.md"
        return self.site.language_of(item) == lang and not index


def pair_translations(site: Site, pages: list[Page]) -> list[Page]:
    """``pages`` with ``alternates`` filled in; unchanged without ``languages``.

    Safe to repeat: the build does it again after the app added its own pages.
    """
    if not site.languages:
        return pages
    known = Translations(site, pages)
    return [replace(p, alternates=known.alternates(p)) for p in pages]
