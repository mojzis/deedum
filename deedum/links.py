"""The link graph of a built folder: which page links where (decision 0020).

Links in ``<nav>``, and in a ``<header>`` or ``<footer>`` outside ``<main>`` and
``<article>``, are *nav* links: the site chrome, the same on every page. Every
other ``<a href>`` or ``<area href>`` is a *body* link: one someone wrote into the
page. The checks look at both, because chrome links make every page look connected.
Read-only, like ``check``.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

from deedum.check import Finding, Resolver
from deedum.errors import ConfigError
from deedum.foreign import _INDEX, _NOT_FOUND, _Robots, _url, html_files

BODY = "body"
NAV = "nav"
MAX_DEPTH = 3
_CHROME = frozenset({"header", "footer"})
_CONTENT = frozenset({"main", "article"})
_ANCHORS = frozenset({"a", "area"})


class _Links(_Robots):
    """The title and every ``(href, kind)`` of one page, in a single pass."""

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.links: list[tuple[str, str]] = []
        self._in_title = False
        self._nav = 0
        self._chrome = 0
        self._content = 0
        self._svg = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super().handle_starttag(tag, attrs)
        found = {k.lower(): (v or "") for k, v in attrs}
        self._svg += tag == "svg"
        if tag == "title" and not self._svg and not self.title:
            self._in_title = True
        self._content += tag in _CONTENT
        self._nav += tag == "nav" or found.get("role", "").lower() == "navigation"
        self._chrome += tag in _CHROME and not self._content
        if tag in _ANCHORS and (href := found.get("href", "").strip()):
            self.links.append((href, NAV if self._nav or self._chrome else BODY))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag == "svg":
            self._svg = max(0, self._svg - 1)
        if tag in _CONTENT:
            self._content = max(0, self._content - 1)
        if tag == "nav":
            self._nav = max(0, self._nav - 1)
        if tag in _CHROME and self._chrome and not self._content:
            self._chrome -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


@dataclass
class PageNode:
    """One page of the graph; ``depth`` is clicks from home, None if unreachable."""

    file: str
    url: str
    title: str
    noindex: bool
    depth: int | None = None
    links_in: dict[str, set[str]] = field(default_factory=dict)
    links_out: dict[str, set[str]] = field(default_factory=dict)

    def sources(self, kind: str) -> list[str]:
        """Pages linking here with a ``kind`` link."""
        return sorted(f for f, kinds in self.links_in.items() if kind in kinds)

    def targets(self, kind: str) -> list[str]:
        """Pages this page links to with a ``kind`` link."""
        return sorted(f for f, kinds in self.links_out.items() if kind in kinds)


@dataclass
class LinkGraph:
    """Every page by file, the home page's file and the findings."""

    pages: dict[str, PageNode]
    home: str | None
    max_depth: int = MAX_DEPTH
    findings: list[Finding] = field(default_factory=list)
    language_homes: tuple[str, ...] = ()

    @property
    def homes(self) -> tuple[str, ...]:
        """Where a visitor starts: the home page, and that of each language."""
        return (*([self.home] if self.home else []), *self.language_homes)

    @property
    def links(self) -> list[tuple[str, str, str]]:
        """Every ``(from, to, kind)``, sorted."""
        return sorted(
            (node.file, to, kind)
            for node in self.pages.values()
            for to, kinds in node.links_out.items()
            for kind in kinds
        )

    @property
    def summary(self) -> str:
        """The closing line of the printed report."""
        links = self.links
        body = sum(kind == BODY for *_, kind in links)
        return (
            f"{len(self.pages)} pages, {body} body links, {len(links) - body} "
            f"nav links: {len(self.findings)} warnings"
        )

    def table(self) -> list[str]:
        """One line per page, fewest body links in first: where linking is thin."""
        rows = [("page", "depth", "in body", "in nav", "out body", "title")]
        order = sorted(self.pages.values(), key=lambda n: (len(n.sources(BODY)), n.url))
        rows.extend(
            (
                node.url,
                "-" if node.depth is None else str(node.depth),
                str(len(node.sources(BODY))),
                str(len(node.sources(NAV))),
                str(len(node.targets(BODY))),
                node.title,
            )
            for node in order
        )
        widths = [max(len(row[i]) for row in rows) for i in range(5)]
        return [
            "  ".join(
                [row[0].ljust(widths[0])]
                + [cell.rjust(w) for cell, w in zip(row[1:5], widths[1:], strict=True)]
                + [row[5]]
            ).rstrip()
            for row in rows
        ]

    def to_json(self) -> dict[str, Any]:
        """The graph as plain data: pages, links and findings, keyed by URL."""
        url = {f: n.url for f, n in self.pages.items()}
        return {
            "home": url.get(self.home or ""),
            "pages": [
                {
                    "url": n.url,
                    "title": n.title,
                    "depth": n.depth,
                    "noindex": n.noindex,
                    "in_body": [url[f] for f in n.sources(BODY)],
                    "in_nav": [url[f] for f in n.sources(NAV)],
                    "out_body": [url[f] for f in n.targets(BODY)],
                    "out_nav": [url[f] for f in n.targets(NAV)],
                }
                for n in sorted(self.pages.values(), key=lambda n: n.url)
            ],
            "links": [
                {"from": url[a], "to": url[b], "kind": kind}
                for a, b, kind in self.links
            ],
            "findings": [
                {"page": f.page, "level": f.level, "detail": f.detail}
                for f in self.findings
            ],
        }

    def to_html(self) -> str:
        """A standalone page drawing the graph; open it in a browser."""
        template = files("deedum").joinpath("links.html").read_text(encoding="utf-8")
        data = json.dumps(self.to_json(), ensure_ascii=False).replace("</", "<\\/")
        return template.replace("/*DATA*/null", data)


def _depths(graph: LinkGraph) -> None:
    """Clicks from home over every link, nav included: how a visitor gets there.

    A page in a language folder counts from that language's home, and links
    between languages do not count: the language switch reaches every translation,
    so it would hide the pages a reader of one language cannot find.
    """
    pages = graph.pages

    def language(file: str) -> str:
        home = f"{file.partition('/')[0]}/{_INDEX}"
        return home if home in graph.language_homes else ""

    for home in graph.homes:
        pages[home].depth = 0
    queue = deque(graph.homes)
    while queue:
        here = pages[queue.popleft()]
        for to in sorted(here.links_out):
            if pages[to].depth is None and language(to) == language(here.file):
                pages[to].depth = (here.depth or 0) + 1
                queue.append(to)


def _findings(graph: LinkGraph) -> list[Finding]:
    found = []
    for node in graph.pages.values():
        if node.noindex or node.file in graph.homes:
            continue
        if not node.links_in:
            found.append(Finding(node.url, 0, "warning", "orphan: no page links here"))
        elif node.depth is None:
            found.append(
                Finding(node.url, 0, "warning", "unreachable: not linked from home")
            )
        elif node.depth > graph.max_depth:
            why = f"deep: {node.depth} clicks from home (more than {graph.max_depth})"
            found.append(Finding(node.url, 0, "warning", why))
        if not node.targets(BODY):
            why = "dead end: the page body links to no other page"
            found.append(Finding(node.url, 0, "warning", why))
    return sorted(found)


def link_graph(
    folder: Path,
    base_path: str = "/",
    max_depth: int = MAX_DEPTH,
    languages: Iterable[str] = (),
) -> LinkGraph:
    """The link graph of every ``*.html`` page below ``folder``, with findings.

    ``404.html`` is left out. Noindex pages are in the graph but never flagged.
    ``languages`` are the site's language folders, each with its own home.
    Raises ConfigError when ``folder`` is missing or not a folder.
    """
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        why = "a symlink" if folder.is_symlink() else "not an existing folder"
        msg = f"cannot read links in {str(folder)!r}: it is {why}"
        raise ConfigError(msg, hint="pass the folder your site was built into")
    resolver = Resolver(folder, base_path)
    scans: dict[str, _Links] = {}
    for rel, path in html_files(folder):
        if rel == _NOT_FOUND:
            continue
        scan = _Links()
        scan.feed(path.read_bytes().decode("utf-8", errors="replace"))
        scan.close()
        scans[rel] = scan
    pages = {
        rel: PageNode(rel, base_path + _url(rel), " ".join(s.title.split()), s.noindex)
        for rel, s in scans.items()
    }
    for rel, scan in scans.items():
        for href, kind in scan.links:
            to = resolver.locate(rel, href)
            if to is None or to == rel or to not in pages:
                continue
            pages[rel].links_out.setdefault(to, set()).add(kind)
            pages[to].links_in.setdefault(rel, set()).add(kind)
    home = _INDEX if _INDEX in pages else None
    others = tuple(f for code in languages if (f := f"{code}/{_INDEX}") in pages)
    graph = LinkGraph(pages, home, max_depth, language_homes=others)
    _depths(graph)
    graph.findings = _findings(graph)
    return graph
