"""Read a target site's content and data folders (R7, R8, R9). Writes nothing."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, TypeAlias

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token
from markupsafe import Markup

from deedum.errors import ContentError
from deedum.languages import pair_translations
from deedum.site import Page, Site

_MD = MarkdownIt("commonmark").enable("table")
_DESCRIPTION_MAX = 160
_STR_KEYS = ("title", "description", "slug", "template", "image", "lang")
_BOOL_KEYS = ("draft", "noindex")
_RESERVED = ("url", "output", "body", "source", "collection", "meta", "source_path")
_DATA_SUFFIXES = (".yaml", ".yml", ".toml", ".json")
_SPACES = re.compile(r"\s+")


def _rel(site: Site, path: Path) -> str:
    return path.relative_to(site.root).as_posix()


# ---- frontmatter -----------------------------------------------------------


def _split_frontmatter(text: str, rel: str) -> tuple[str, str | None]:
    """Return ``(body, yaml_text)``; ``yaml_text`` is None without frontmatter."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip() != "---":
        return text, None
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            return "".join(lines[i + 1 :]), "".join(lines[1:i])
    msg = f"{rel}: frontmatter opened with '---' is never closed"
    raise ContentError(msg, hint="add a closing '---' line after the frontmatter")


def _parse_frontmatter(yaml_text: str, rel: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as err:
        msg = f"{rel}: invalid frontmatter YAML: {err}"
        raise ContentError(msg) from err
    if data is None:
        return {}
    if not isinstance(data, dict):
        msg = f"{rel}: frontmatter must be a mapping, got {type(data).__name__}"
        raise ContentError(msg)
    for key in data:
        if not isinstance(key, str):
            msg = f"{rel}: frontmatter key {key!r} must be a string"
            raise ContentError(msg)
    return data


def validate_entry(text: str, rel: str) -> None:
    """Raise ContentError unless ``text`` has valid frontmatter, as ``rel`` would."""
    _, yaml_text = _split_frontmatter(text, rel)
    meta = {} if yaml_text is None else _parse_frontmatter(yaml_text, rel)
    _check_types(meta, rel)
    for key in ("date", "updated"):
        _as_date(meta.get(key), key, rel)


def _check_types(meta: Mapping[str, Any], rel: str) -> None:
    for key in _RESERVED:
        if key in meta:
            msg = f"{rel}: frontmatter key {key!r} is reserved: deedum derives it"
            raise ContentError(msg)
    for key in _STR_KEYS:
        if key in meta and not isinstance(meta[key], str):
            msg = f"{rel}: frontmatter key {key!r} must be a string"
            raise ContentError(msg)
    for key in _BOOL_KEYS:
        if key in meta and not isinstance(meta[key], bool):
            msg = f"{rel}: frontmatter key {key!r} must be true or false"
            raise ContentError(msg, hint=f"write `{key}: true`, without quotes")
    alt = meta.get("alternates", {})
    if not isinstance(alt, Mapping) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in alt.items()
    ):
        msg = f"{rel}: frontmatter key 'alternates' must map language to path (strings)"
        raise ContentError(msg)


def _as_date(value: Any, key: str, rel: str) -> date | datetime | None:
    """A YAML date/datetime or ISO string; naive datetimes become UTC."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError:
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                msg = (
                    f"{rel}: frontmatter key {key!r}: {value!r} is not an ISO 8601 date"
                )
                raise ContentError(msg, hint="example: 2024-03-01") from None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return value
    msg = f"{rel}: frontmatter key {key!r} must be a date or ISO 8601 string"
    raise ContentError(msg)


def _read_text(path: Path, rel: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as err:
        msg = f"{rel}: not valid UTF-8 ({err.reason} at byte {err.start})"
        raise ContentError(msg) from err
    except OSError as err:
        msg = f"{rel}: cannot read file ({err.strerror})"
        raise ContentError(msg) from err


# ---- markdown --------------------------------------------------------------


def _plain_text(inline: Token) -> str:
    """Text and inline-code content of an inline token; images are dropped."""
    parts: list[str] = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return _SPACES.sub(" ", "".join(parts)).strip()


def _take_h1(tokens: list[Token]) -> tuple[str | None, list[Token]]:
    """Return the first h1's text and the tokens without it."""
    for i, tok in enumerate(tokens[:-2]):
        if tok.type == "heading_open" and tok.tag == "h1":
            return _plain_text(tokens[i + 1]), tokens[:i] + tokens[i + 3 :]
    return None, tokens


def _truncate(text: str) -> str:
    if len(text) <= _DESCRIPTION_MAX:
        return text
    head = text[: _DESCRIPTION_MAX - 1]
    if not text[_DESCRIPTION_MAX - 1].isspace():
        cut = max((m.start() for m in _SPACES.finditer(head)), default=0)
        head = head[:cut] if cut else head
    return f"{head.rstrip()}…"


def _first_paragraph(tokens: list[Token]) -> str:
    for i, tok in enumerate(tokens[:-1]):
        if tok.type == "paragraph_open" and tok.level == 0:
            return _truncate(_plain_text(tokens[i + 1]))
    return ""


# ---- slides ----------------------------------------------------------------

_NOTE = "Note:"


@dataclass(frozen=True)
class Slide:
    """One slide of a deck: its HTML and the speaker notes after ``Note:``."""

    body: Markup
    notes: Markup


def _note_start(tokens: list[Token]) -> int | None:
    """Index of the top-level paragraph that opens with ``Note:``, if any."""
    for i, tok in enumerate(tokens[:-1]):
        inline = tokens[i + 1]
        if (
            tok.type == "paragraph_open"
            and tok.level == 0
            and inline.children
            and inline.children[0].type == "text"
            and inline.children[0].content.startswith(_NOTE)
        ):
            return i
    return None


def _render(tokens: list[Token]) -> Markup:
    html = _MD.renderer.render(tokens, _MD.options, {})
    return Markup(html)  # noqa: S704 -- owner-authored markdown, as for page bodies


def _slide(tokens: list[Token]) -> Slide:
    cut = _note_start(tokens)
    if cut is None:
        return Slide(body=_render(tokens), notes=Markup(""))
    first = tokens[cut + 1].children[0]  # ty: ignore[not-subscriptable]
    first.content = first.content.removeprefix(_NOTE).lstrip()
    return Slide(body=_render(tokens[:cut]), notes=_render(tokens[cut:]))


def split_slides(source: str) -> list[Slide]:
    """Split markdown into slides at top-level ``---`` rules (decision 0017).

    The first ``# heading`` stays on the first slide. Within a slide, a paragraph
    starting with ``Note:`` and everything after it become speaker notes.
    """
    slides: list[Slide] = []
    chunk: list[Token] = []
    for tok in _MD.parse(source):
        if tok.type == "hr" and tok.level == 0:
            slides.append(_slide(chunk))
            chunk = []
        else:
            chunk.append(tok)
    slides.append(_slide(chunk))
    return [s for s in slides if s.body.strip() or s.notes.strip()]


# ---- pages -----------------------------------------------------------------


def _find_markdown(folder: Path) -> list[Path]:
    found: list[Path] = []
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith(("_", ".")) or entry.is_symlink():
            continue
        if entry.is_dir():
            found.extend(_find_markdown(entry))
        elif entry.suffix == ".md" and entry.is_file():
            found.append(entry)
    return found


_Folders: TypeAlias = dict[tuple[str, ...], str]


def _check_slug(slug: str, rel: str) -> str:
    if not slug or "/" in slug or slug in (".", ".."):
        msg = f"{rel}: frontmatter key 'slug' {slug!r} must be a single path segment"
        raise ContentError(msg)
    return slug


def _folder_slugs(site: Site, paths: list[Path]) -> _Folders:
    """The ``slug`` each folder inside a language folder is renamed to.

    It comes from the folder's own page: ``team.md`` next to ``team/``, or
    ``team/index.md``. A draft counts, so publishing it moves no address.
    """
    slugs: _Folders = {}
    for path in paths:
        parts = path.relative_to(site.root / site.content).with_suffix("").parts
        if site.language_at("/".join(parts)) == site.lang:
            continue
        is_index = parts[-1] == "index"
        folder = parts[:-1] if is_index else parts
        names_folder = is_index or path.with_suffix("").is_dir()
        if len(folder) == 1 or not names_folder:
            continue
        rel = _rel(site, path)
        slug = _read_entry(path, rel)[0].get("slug")
        if slug is not None and not (is_index and folder in slugs):
            slugs[folder] = _check_slug(slug, rel)
    return slugs


def _url_for(
    rel_parts: tuple[str, ...], slug: str | None, rel: str, folders: _Folders
) -> str:
    *dirs, name = (
        folders.get(rel_parts[: i + 1], part) for i, part in enumerate(rel_parts)
    )
    stem = name.removesuffix(".md")
    if stem == "index":
        if slug is not None and rel_parts[:-1] not in folders:
            msg = f"{rel}: 'slug' is not allowed on an index.md"
            raise ContentError(msg)
        return "/".join(dirs) + "/" if dirs else ""
    if slug is not None:
        stem = _check_slug(slug, rel)
    return "/".join([*dirs, stem]) + "/"


def _fallback_title(site: Site, rel_parts: tuple[str, ...]) -> str:
    *dirs, name = rel_parts
    stem = name.removesuffix(".md")
    if stem != "index":
        return stem
    return dirs[-1] if dirs else site.title


def _template_for(site: Site, collection: str, meta: Mapping[str, Any]) -> str:
    if "template" in meta:
        return meta["template"]
    if collection and (site.root / site.templates / f"{collection}.html").exists():
        return f"{collection}.html"
    return "page.html"


def _read_entry(path: Path, rel: str) -> tuple[dict[str, Any], str]:
    """The checked frontmatter of a content file and the markdown below it."""
    body_text, yaml_text = _split_frontmatter(_read_text(path, rel), rel)
    meta = {} if yaml_text is None else _parse_frontmatter(yaml_text, rel)
    _check_types(meta, rel)
    return meta, body_text


def _load_page(site: Site, path: Path, rel: str, folders: _Folders) -> Page | None:
    content_root = site.root / site.content
    rel_parts = path.relative_to(content_root).parts
    meta, body_text = _read_entry(path, rel)
    url = _url_for(rel_parts, meta.get("slug"), rel, folders)
    lang = site.language_at("/".join(rel_parts))
    if lang != site.lang:
        rel_parts = rel_parts[1:]
    when = _as_date(meta.get("date"), "date", rel)
    updated = _as_date(meta.get("updated"), "updated", rel)
    if meta.get("draft"):
        return None
    tokens = _MD.parse(body_text)
    description = meta.get("description") or _first_paragraph(tokens)
    h1, rendered = (None, tokens) if "title" in meta else _take_h1(tokens)
    title = meta.get("title") or h1 or _fallback_title(site, rel_parts)
    html = _MD.renderer.render(rendered, _MD.options, {})
    collection = rel_parts[0] if len(rel_parts) > 1 else ""
    return Page(
        url=url,
        output=f"{url}index.html",
        title=title,
        description=description,
        body=Markup(html),  # noqa: S704 -- owner-authored markdown, marked safe once here
        source=body_text,
        template=_template_for(site, collection, meta),
        date=when,
        updated=updated,
        collection=collection,
        image=meta.get("image", ""),
        noindex=meta.get("noindex", False),
        lang=meta.get("lang", lang),
        alternates=dict(meta.get("alternates", {})),
        meta=meta,
        source_path=path,
    )


def load_pages(site: Site) -> list[Page]:
    """Every ``content/**/*.md`` as a Page, sorted by url. No folder gives ``[]``."""
    content_root = site.root / site.content
    if not content_root.is_dir():
        return []
    pages: dict[str, Page] = {}
    sources: dict[str, str] = {}
    paths = _find_markdown(content_root)
    folders = _folder_slugs(site, paths) if site.languages else {}
    for path in paths:
        rel = _rel(site, path)
        page = _load_page(site, path, rel, folders)
        if page is None:
            continue
        if page.url in pages:
            msg = f"{rel} and {sources[page.url]} both produce url '/{page.url}'"
            raise ContentError(msg, hint="rename one file or give it a `slug`")
        pages[page.url] = page
        sources[page.url] = rel
    return pair_translations(site, [pages[url] for url in sorted(pages)])


# ---- collections and data --------------------------------------------------


def _sort_key(page: Page) -> tuple[int, float, str, str]:
    when = page.date
    if when is None:
        return (1, 0.0, page.title, page.url)
    if not isinstance(when, datetime):
        when = datetime.combine(when, time(), tzinfo=UTC)
    return (0, -when.timestamp(), page.title, page.url)


def build_collections(pages: Iterable[Page]) -> dict[str, list[Page]]:
    """Group pages by collection, minus each collection's own index page."""
    groups: dict[str, list[Page]] = {}
    for page in pages:
        if page.collection and page.url != f"{page.collection}/":
            groups.setdefault(page.collection, []).append(page)
    return {name: sorted(items, key=_sort_key) for name, items in groups.items()}


def _load_yaml(text: str) -> Any:
    return yaml.safe_load(text)


_PARSERS: dict[str, tuple[Callable[[str], Any], tuple[type[Exception], ...]]] = {
    ".yaml": (_load_yaml, (yaml.YAMLError,)),
    ".yml": (_load_yaml, (yaml.YAMLError,)),
    ".toml": (tomllib.loads, (tomllib.TOMLDecodeError,)),
    ".json": (json.loads, (json.JSONDecodeError,)),
}


def load_data(site: Site) -> dict[str, Any]:
    """Parse the top-level files of the data folder, keyed by file stem."""
    folder = site.root / site.data
    if not folder.is_dir():
        return {}
    data: dict[str, Any] = {}
    seen: dict[str, str] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix not in _DATA_SUFFIXES or not path.is_file():
            continue
        rel = _rel(site, path)
        if path.stem in seen:
            msg = f"{rel} and {seen[path.stem]} both define data '{path.stem}'"
            raise ContentError(msg, hint="keep one file per name")
        seen[path.stem] = rel
        parse, errors = _PARSERS[path.suffix]
        try:
            data[path.stem] = parse(_read_text(path, rel))
        except errors as err:
            msg = f"{rel}: cannot parse {path.suffix} data: {err}"
            raise ContentError(msg) from err
    return data
