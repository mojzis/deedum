"""Render a built folder in headless Chromium: screenshots and layout findings.

See decision 0019. Serves the folder read-only on ``127.0.0.1``, opens every page at
every width, saves a full-page screenshot, runs ``layout.js`` in the page and saves a
cropped screenshot with each finding's element outlined. Needs the ``layout`` extra
(Playwright) and a Chromium that Playwright can launch.
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from PIL import Image

from deedum.errors import ConfigError, DeedumError
from deedum.foreign import _url, html_files
from deedum.serve import serving

if TYPE_CHECKING:
    # Clip, the type of screenshot(clip=...), is not re-exported by sync_api.
    from playwright._impl._api_structures import Clip
    from playwright.sync_api import Browser, Page

DEFAULT_WIDTHS = (375,)
SHOT_WIDTH = 400
HEIGHT = 800
PAD = 24
MAX_CROP = 1600
MAX_CROPS = 10
LOAD_TIMEOUT_MS = 15_000
HTTP_ERROR = 400
MARKER = ".deedum-layout"
_SCRIPT = Path(__file__).with_name("layout.js")
_INSTALL_HINT = "uv add 'deedum[layout]' && uv run playwright install chromium"


@dataclass(frozen=True, order=True)
class LayoutFinding:
    """One problem on one page at one viewport width."""

    page: str
    width: int
    level: str
    kind: str
    selector: str
    detail: str
    shot: str = ""

    def __str__(self) -> str:
        where = f" {self.selector}:" if self.selector else ""
        shot = f" [shot {self.shot}]" if self.shot else ""
        return (
            f"{self.level} {self.page} @{self.width}: {self.kind}{where} "
            f"{self.detail}{shot}"
        )


@dataclass(frozen=True)
class LayoutReport:
    """Pages and widths looked at, the findings, and where the screenshots went."""

    pages: int
    widths: tuple[int, ...]
    shots: Path
    findings: list[LayoutFinding] = field(default_factory=list)
    shot_width: int = SHOT_WIDTH

    @property
    def overview(self) -> str:
        """Where the page screenshots are and how they are scaled."""
        scaled = [
            f"{w} px shown at {self.shot_width} px"
            for w in self.widths
            if w > self.shot_width
        ]
        note = f" ({'; '.join(scaled)})" if scaled else ""
        return f"shots {self.shots}{note}"

    @property
    def errors(self) -> int:
        """How many findings are errors."""
        return sum(f.level == "error" for f in self.findings)

    @property
    def warnings(self) -> int:
        """How many findings are warnings."""
        return len(self.findings) - self.errors

    @property
    def lines(self) -> list[str]:
        """One line per finding; the same finding on several pages is one line.

        Shared templates repeat a bug on every page; listing it once keeps the
        report short. The line names the first page and counts the others.
        """
        groups: dict[tuple, list[LayoutFinding]] = {}
        for f in self.findings:
            key = (f.width, f.level, f.kind, f.selector, f.detail)
            groups.setdefault(key, []).append(f)
        out = []
        for same in groups.values():
            more = len(same) - 1
            out.append(str(same[0]) + (f" (and {more} more pages)" if more else ""))
        return out

    @property
    def summary(self) -> str:
        """The closing line of the printed report."""
        widths = ", ".join(str(w) for w in self.widths)
        return (
            f"rendered {self.pages} pages at {widths} px: "
            f"{self.errors} errors, {self.warnings} warnings"
        )


def default_shots(folder: Path) -> Path:
    """A temp folder for ``folder``'s screenshots, stable between runs."""
    digest = hashlib.sha256(str(folder.resolve()).encode()).hexdigest()[:10]
    return Path(tempfile.gettempdir()) / "deedum-layout" / digest


def _own(shots: Path) -> None:
    """Make ``shots`` deedum's folder; refuse one with files deedum did not put."""
    if shots.is_symlink() or (shots.exists() and not shots.is_dir()):
        msg = f"screenshot folder {shots} is not a folder"
        raise ConfigError(msg)
    if shots.is_dir() and any(shots.iterdir()) and not (shots / MARKER).is_file():
        msg = f"screenshot folder {shots} is not empty and was not made by deedum"
        raise ConfigError(msg, hint="pass an empty or new folder to --shots")
    shots.mkdir(parents=True, exist_ok=True)
    (shots / MARKER).write_text("screenshots by deedum layout\n", encoding="utf-8")


def prepare_shots(shots: Path) -> None:
    """Empty ``shots`` for a new run; refuse a folder deedum did not make."""
    _own(shots)
    shutil.rmtree(shots)
    _own(shots)


def shot_path(shots: Path, width: int, rel: str, number: int = 0) -> Path:
    """Where the screenshot of page ``rel`` at ``width`` goes; ``number`` > 0 crops."""
    stem = rel.removesuffix(".html")
    suffix = f"-{number}" if number else ""
    return shots / str(width) / f"{stem}{suffix}.png"


def clip(box: dict[str, float], page_width: float, page_height: float) -> Clip:
    """``box`` grown by ``PAD``, kept inside the page and at most ``MAX_CROP`` tall."""
    x = max(0.0, box["x"] - PAD)
    y = max(0.0, box["y"] - PAD)
    right = min(page_width, box["x"] + box["width"] + PAD)
    bottom = min(page_height, box["y"] + box["height"] + PAD, y + MAX_CROP)
    return {
        "x": x,
        "y": y,
        "width": max(1.0, right - x),
        "height": max(1.0, bottom - y),
    }


def selected(folder: Path, only: list[str]) -> list[str]:
    """Relative paths of the pages to render: every ``*.html``, or those matching."""
    rels = [rel for rel, _ in html_files(folder)]
    return [rel for rel in rels if not only or any(fnmatch(rel, p) for p in only)]


class _Listener:
    """Collects what the page reports while it loads: script, console, network."""

    def __init__(self, origin: str) -> None:
        self.origin = origin
        self.found: list[tuple[str, str, str]] = []

    def attach(self, page: Page) -> None:
        page.on(
            "pageerror", lambda error: self._add("error", "script-error", error.message)
        )
        page.on("console", self._console)
        page.on("requestfailed", self._failed)
        page.on("response", self._response)

    def _add(self, level: str, kind: str, detail: str) -> None:
        self.found.append((level, kind, detail.strip().splitlines()[0][:300]))

    def _level(self, url: str) -> str:
        return "error" if url.startswith(self.origin) else "warning"

    def _console(self, message: Any) -> None:
        text = message.text
        if message.type == "error" and not text.startswith("Failed to load resource"):
            self._add("warning", "console-error", text)

    def _failed(self, request: Any) -> None:
        url = request.url
        self._add(self._level(url), "request-failed", f"{url}: {request.failure}")

    def _response(self, response: Any) -> None:
        url = response.url
        if response.status >= HTTP_ERROR and urlsplit(url).path != "/favicon.ico":
            self._add(self._level(url), "request-failed", f"{url}: {response.status}")


def _look(
    page: Page, script: str, rel: str, width: int, shots: Path
) -> list[LayoutFinding]:
    """Run the detection script on the loaded page; save the crops it asks for."""
    raw: list[dict] = page.evaluate(script)
    size = page.evaluate(
        "() => [document.documentElement.scrollWidth,"
        " document.documentElement.scrollHeight]"
    )
    findings = []
    for number, item in enumerate(raw):
        shot = ""
        if number < MAX_CROPS:
            path = shot_path(shots, width, rel, number + 1)
            marked = page.locator(f'[data-deedum-finding="{number}"]')
            if marked.count():
                marked.first.evaluate(
                    "el => { el.style.outline = '3px solid #e00';"
                    " el.style.outlineOffset = '-1px'; }"
                )
            page.screenshot(
                path=path, full_page=True, clip=clip(item["box"], size[0], size[1])
            )
            if marked.count():
                marked.first.evaluate("el => { el.style.outline = '' }")
            shot = str(path)
        findings.append(
            LayoutFinding(
                rel,
                width,
                item["level"],
                item["kind"],
                item["selector"],
                item["detail"],
                shot,
            )
        )
    return findings


@dataclass(frozen=True)
class _Run:
    """What every page render of one run shares."""

    address: str
    shots: Path
    script: str
    shot_width: int


def shrink(path: Path, width: int) -> None:
    """Scale the PNG at ``path`` down to ``width`` px wide, if it is wider."""
    with Image.open(path) as image:
        if image.width <= width:
            return
        height = max(1, round(image.height * width / image.width))
        small = image.resize((width, height), Image.Resampling.LANCZOS)
    small.save(path, optimize=True)


def _open(browser: Browser, width: int, scale: float = 1) -> Page:
    """A blank page in a fresh context; close it with ``page.context.close()``."""
    context = browser.new_context(
        viewport={"width": width, "height": HEIGHT}, device_scale_factor=scale
    )
    return context.new_page()


def _load(page: Page, run: _Run, rel: str) -> None:
    page.goto(run.address + _url(rel), wait_until="load", timeout=LOAD_TIMEOUT_MS)
    page.evaluate("() => document.fonts.ready.then(() => true)")


def _render(browser: Browser, run: _Run, rel: str, width: int) -> list[LayoutFinding]:
    page = _open(browser, width)
    try:
        listener = _Listener(urlsplit(run.address)._replace(path="").geturl())
        listener.attach(page)
        _load(page, run, rel)
        overview = shot_path(run.shots, width, rel)
        page.screenshot(path=overview, full_page=True)
        shrink(overview, run.shot_width)
        found = _look(page, run.script, rel, width, run.shots)
        found += [
            LayoutFinding(rel, width, level, kind, "", detail)
            for level, kind, detail in listener.found
        ]
        return found
    finally:
        page.context.close()


@contextmanager
def chromium() -> Generator[Browser]:
    """A headless Chromium from Playwright, or a DeedumError saying what to install."""
    try:
        from playwright.sync_api import Error, sync_playwright  # noqa: PLC0415
    except ImportError as err:
        msg = "deedum layout needs Playwright, which is not installed"
        raise DeedumError(msg, hint=_INSTALL_HINT) from err
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Error as err:
            msg = f"cannot start Chromium: {str(err).strip().splitlines()[0]}"
            raise DeedumError(msg, hint="uv run playwright install chromium") from err
        try:
            yield browser
        finally:
            browser.close()


def check_layout(  # noqa: PLR0913 -- every option of the command
    folder: Path,
    base_path: str,
    *,
    widths: tuple[int, ...] = DEFAULT_WIDTHS,
    shots: Path | None = None,
    only: list[str] | None = None,
    shot_width: int = SHOT_WIDTH,
    complain: Callable[[str], None] = print,
    browser: Callable[[], Any] = chromium,
) -> LayoutReport:
    """Render every page of ``folder`` at each width; screenshots go to ``shots``."""
    _built(folder)
    rels = selected(folder, only or [])
    widths = tuple(sorted(set(widths)))
    shots = (shots or default_shots(folder)).absolute()
    prepare_shots(shots)
    script = _SCRIPT.read_text(encoding="utf-8")
    findings: list[LayoutFinding] = []
    with browser() as chrome, serving(folder, base_path, complain) as address:
        run = _Run(address, shots, script, shot_width)
        for width in widths:
            for rel in rels:
                findings += _render(chrome, run, rel, width)
    return LayoutReport(len(rels), widths, shots, sorted(findings), shot_width)


def _built(folder: Path) -> None:
    if folder.is_symlink() or not folder.is_dir():
        msg = f"layout folder {folder} is not a folder"
        raise ConfigError(msg, hint="build first, or pass the built folder")


def page_rel(folder: Path, page: str) -> str:
    """The built file for ``page``: ``about/``, ``/about/`` or ``about/index.html``."""
    rel = page.strip().lstrip("/")
    if not rel.endswith(".html"):
        rel = (
            f"{rel}/index.html" if rel and not rel.endswith("/") else f"{rel}index.html"
        )
    if rel not in {r for r, _ in html_files(folder)}:
        msg = f"no page {page!r} in {folder}"
        raise ConfigError(msg, hint="use a page path that deedum layout printed")
    return rel


def zoom_path(shots: Path, width: int, rel: str) -> Path:
    """The next free ``zoom/WIDTH/<page>-N.png`` under ``shots``."""
    stem = shots / "zoom" / str(width) / rel.removesuffix(".html")
    number = 1
    while (path := stem.with_name(f"{stem.name}-{number}.png")).exists():
        number += 1
    return path


def zoom(  # noqa: PLR0913 -- every option of the command
    folder: Path,
    base_path: str,
    page: str,
    *,
    width: int = DEFAULT_WIDTHS[0],
    selector: str | None = None,
    region: tuple[float, float, float, float] | None = None,
    scale: float = 1,
    shots: Path | None = None,
    complain: Callable[[str], None] = print,
    browser: Callable[[], Any] = chromium,
) -> Path:
    """Screenshot part of one page at full size: an element, a region, or all of it.

    ``region`` is ``x, y, width, height`` in page CSS px (the ``layout`` overview is
    scaled down by its width over the shot width). ``scale`` > 1 renders sharper.
    """
    _built(folder)
    rel = page_rel(folder, page)
    shots = (shots or default_shots(folder)).absolute()
    _own(shots)
    path = zoom_path(shots, width, rel)
    with browser() as chrome, serving(folder, base_path, complain) as address:
        run = _Run(address, shots, "", SHOT_WIDTH)
        view = _open(chrome, width, scale)
        try:
            _load(view, run, rel)
            if selector:
                found = view.locator(selector)
                if not found.count():
                    msg = f"no element matches {selector!r} on {rel} at {width} px"
                    raise ConfigError(msg)
                found.first.screenshot(path=path)
            elif region:
                x, y, w, h = region
                box = {"x": x, "y": y, "width": w, "height": h}
                view.screenshot(path=path, full_page=True, clip=_clip(box))
            else:
                view.screenshot(path=path, full_page=True)
        finally:
            view.context.close()
    return path


_MARK_USES = """name => {
  const uses = [];
  for (const el of document.body.querySelectorAll("*")) {
    const url = el instanceof HTMLImageElement ? (el.currentSrc || el.src) : "";
    const bg = getComputedStyle(el).backgroundImage;
    if (url.includes(name) || bg.includes(name)) {
      el.setAttribute("data-deedum-use", String(uses.length));
      uses.push(el.localName);
    }
  }
  return uses.length;
}"""


def pages_using(folder: Path, name: str) -> list[str]:
    """Built pages whose HTML names ``name`` (an image file name or path part)."""
    return [
        rel
        for rel, path in html_files(folder)
        if name in path.read_text(encoding="utf-8", errors="replace")
    ]


def shoot_image(  # noqa: PLR0913 -- every option of the command
    folder: Path,
    base_path: str,
    name: str,
    *,
    widths: tuple[int, ...] = DEFAULT_WIDTHS,
    scale: float = 1,
    shots: Path | None = None,
    complain: Callable[[str], None] = print,
    browser: Callable[[], Any] = chromium,
) -> list[Path]:
    """Screenshot every element showing image ``name``, on every page, at each width.

    An element shows it as an ``<img>`` or as a CSS background. Pages are found by
    their HTML naming ``name``, so an image set only in a stylesheet is not found.
    """
    _built(folder)
    rels = pages_using(folder, name)
    if not rels:
        msg = f"no page in {folder} uses {name!r}"
        raise ConfigError(msg, hint="pass the image's file name, e.g. hero.jpg")
    shots = (shots or default_shots(folder)).absolute()
    _own(shots)
    paths: list[Path] = []
    with browser() as chrome, serving(folder, base_path, complain) as address:
        run = _Run(address, shots, "", SHOT_WIDTH)
        for width in sorted(set(widths)):
            for rel in rels:
                view = _open(chrome, width, scale)
                try:
                    _load(view, run, rel)
                    count = view.evaluate(_MARK_USES, name)
                    for number in range(count):
                        path = zoom_path(shots, width, rel)
                        used = view.locator(f'[data-deedum-use="{number}"]')
                        used.scroll_into_view_if_needed()
                        used.screenshot(path=path)
                        paths.append(path)
                finally:
                    view.context.close()
    return paths


def _clip(box: dict[str, float]) -> Clip:
    return {
        "x": box["x"],
        "y": box["y"],
        "width": box["width"],
        "height": box["height"],
    }
