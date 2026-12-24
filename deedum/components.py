"""Tag components in markdown: parsing and rendering (decision 0022).

``<note title="x">...</note>`` at the start of a line is a component when a template
``_components/note.html`` exists. Parsing happens while pages load, so mistakes stop
the build before the output is cleared. Rendering needs the build's Jinja environment
and happens when ``page.body`` is read while one is active.
"""

from __future__ import annotations

import html
import re
import textwrap
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from html.entities import html5
from typing import TYPE_CHECKING, Any, NoReturn
from weakref import WeakKeyDictionary

import jinja2
from jinja2 import nodes
from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.token import Token
from markupsafe import Markup

from deedum.errors import ContentError, DeedumError, RenderError
from deedum.templating import render_error

if TYPE_CHECKING:
    from deedum.site import Page

TOKEN = "component"  # noqa: S105 -- a markdown token type, not a secret
_SCOPE = "deedum_scope"
_TARGET = "deedum_target"

_OPEN = re.compile(r"<([a-z][a-z0-9-]*)(?=[\s/>]|\Z)")
_ATTR = re.compile(r"[A-Za-z_:][A-Za-z0-9_.:-]*")
_VALUE = re.compile(r"\"([^\"]*)\"|'([^']*)'")
_ENTITY = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|([A-Za-z][A-Za-z0-9]*));")


def _template(name: str) -> str:
    return f"_components/{name}.html"


# ---- lookup ----------------------------------------------------------------


def _constant_names(node: nodes.Node) -> list[str] | None:
    """The template names an ``extends``/``include`` spells out; None if dynamic."""
    items = node.items if isinstance(node, (nodes.List, nodes.Tuple)) else [node]
    names = [
        item.value
        for item in items
        if isinstance(item, nodes.Const) and isinstance(item.value, str)
    ]
    return names if len(names) == len(items) else None


class Library:
    """The component templates a site can use, found as the build will find them."""

    def __init__(self, loader: jinja2.BaseLoader) -> None:
        """Look templates up in ``loader``; nothing is read until asked for."""
        self.env = jinja2.Environment(loader=loader, autoescape=True)
        self._loader = loader
        self._known: dict[str, bool] = {}
        self._uses_body: dict[str, bool] = {}

    def __contains__(self, name: str) -> bool:
        """Whether a component template called ``name`` exists."""
        if name not in self._known:
            self._known[name] = self._exists(_template(name))
        return self._known[name]

    def _exists(self, template: str) -> bool:
        try:
            self._loader.get_source(self.env, template)
        except jinja2.TemplateNotFound:
            return False
        except (OSError, UnicodeError):
            return True  # there but unreadable: ``uses_body`` reports it
        return True

    def uses_body(self, name: str) -> bool:
        """Whether the template, or one it pulls in, mentions ``body`` at all."""
        if name not in self._uses_body:
            self._uses_body[name] = self._mentions_body(_template(name))
        return self._uses_body[name]

    def _mentions_body(self, template: str) -> bool:
        seen = {template}
        queue = [template]
        while queue:
            current = queue.pop()
            try:
                source, filename, _ = self._loader.get_source(self.env, current)
            except jinja2.TemplateNotFound:
                continue  # maybe ``ignore missing``; if not, rendering says so
            tree = self.env.parse(source, current, filename)
            if any(node.name == "body" for node in tree.find_all(nodes.Name)):
                return True
            for ref in tree.find_all(
                (nodes.Extends, nodes.Include, nodes.Import, nodes.FromImport)
            ):
                names = _constant_names(ref.template)
                if names is None:
                    return True
                queue += [n for n in names if n not in seen]
                seen.update(names)
        return False


# ---- parsing ---------------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """Where a piece of markdown comes from, and the components it may use."""

    library: Library
    file: str
    page_url: str
    offset: int = 0
    """Lines of the file before the first line of the markdown."""

    def error(self, line: int, tag: str, why: str, hint: str | None = None) -> NoReturn:
        """Raise ContentError for the 0-based ``line`` of this markdown."""
        msg = f"{self.file}:{self.offset + line + 1}: <{tag}> {why}"
        raise ContentError(msg, hint=hint)


@dataclass
class Component:
    """One component tag: its attributes and content."""

    name: str
    attrs: dict[str, str | bool]
    text: str
    first_line: int
    """0-based line of ``text`` in the markdown that holds the tag."""
    tokens: list[Token] | None = None
    """``text`` as markdown; None when the template never uses ``body``."""


def _decode(match: re.Match[str]) -> str:
    # Not html.unescape for names: it would also decode a known prefix of one.
    if name := match[1]:
        return html5.get(f"{name};", match[0])
    return html.unescape(match[0])


def _parse_attrs(
    line: str, pos: int, scope: Scope, number: int, tag: str
) -> tuple[dict[str, str | bool], int, bool]:
    """Read attributes from ``pos``: (attributes, end of the tag, self-closing)."""
    attrs: dict[str, str | bool] = {}
    while True:
        start = pos
        pos = len(line) - len(line[pos:].lstrip())
        if line.startswith(("/>", ">"), pos):
            closed = line[pos] == "/"
            return attrs, pos + 1 + closed, closed
        if pos == len(line):
            why = "has an opening tag that does not end on its line"
            scope.error(number, tag, why, "write the whole tag, up to '>', on one line")
        name = _ATTR.match(line, pos)
        if name is None:
            scope.error(
                number, tag, f"has a malformed attribute at {line[pos:][:40]!r}"
            )
        key = name[0]
        if pos == start:
            scope.error(number, tag, f"needs a space before the attribute {key!r}")
        if key in attrs:
            scope.error(number, tag, f"has the attribute {key!r} twice")
        pos = name.end()
        attrs[key] = True
        if line.startswith("=", pos):
            value = _VALUE.match(line, pos + 1)
            if value is None:
                why = f"needs a quoted value for the attribute {key!r}"
                scope.error(number, tag, why, f'write {key}="value" on one line')
            attrs[key] = _ENTITY.sub(_decode, value[0][1:-1])
            pos = value.end()


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _dedent(first: str, rest: list[str], tag_indent: int) -> tuple[str, int]:
    """Content without common indentation and outer blank lines, and lines dropped.

    ``first`` follows the opening tag on its line, so it counts as indented like the
    tag, but never more than the lines below it.
    """
    pad = min([tag_indent, *(_indent(line) for line in rest if line.strip())])
    lines = textwrap.dedent("\n".join([" " * pad + first, *rest])).split("\n")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    if not filled:
        return "", 0
    return "\n".join(lines[filled[0] : filled[-1] + 1]), filled[0]


def _content(
    state: StateBlock, start: int, end: int, first: str, tag: str
) -> tuple[list[str], int]:
    """Content lines up to the first closing tag, and the closing tag's line."""
    scope: Scope = state.env[_SCOPE]
    closing = re.compile(rf"</{tag}\s*>")
    lines: list[str] = []
    text = first
    line = start
    while (close := closing.search(text)) is None:
        lines.append(text)
        line += 1
        if line >= end or (
            state.sCount[line] < state.blkIndent and not state.isEmpty(line)
        ):
            hint = f"add </{tag}>, inside the same list item or quote as the tag"
            scope.error(start, tag, "is never closed", hint)
        text = state.getLines(line, line + 1, state.blkIndent, False)
    if tail := text[close.end() :].strip():
        scope.error(line, tag, f"has text after its closing tag: {tail!r}")
    return [*lines, text[: close.start()]], line


def _component_rule(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    scope: Scope | None = state.env.get(_SCOPE)
    if scope is None or state.is_code_block(start):
        return False
    line = state.src[state.bMarks[start] + state.tShift[start] : state.eMarks[start]]
    opening = _OPEN.match(line)
    if opening is None or opening[1] not in scope.library:
        return False
    if silent:
        return True
    tag = opening[1]
    attrs, pos, closed = _parse_attrs(line, opening.end(), scope, start, tag)
    text, dropped, last = "", 0, start
    if not closed:
        (first, *rest), last = _content(state, start, end, line[pos:], tag)
        text, dropped = _dedent(first, rest, state.sCount[start] - state.blkIndent)
    elif tail := line[pos:].strip():
        scope.error(start, tag, f"has text after its closing tag: {tail!r}")
    state.line = last + 1
    token = state.push(TOKEN, "", 0)
    token.map = [start, state.line]
    token.content = text
    token.meta = {TOKEN: Component(tag, attrs, text, start + dropped)}
    return True


def _render_rule(
    _renderer: Any, tokens: Sequence[Token], idx: int, _options: Any, env: Any
) -> str:
    jinja_env, page = env[_TARGET]
    return f"{_render_component(tokens[idx].meta[TOKEN], page, jinja_env)}\n"


def _markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark").enable("table")
    md.block.ruler.before(
        "table",
        TOKEN,
        _component_rule,
        {"alt": ["paragraph", "reference", "blockquote"]},
    )
    md.add_render_rule(TOKEN, _render_rule)
    return md


MD = _markdown()
"""The one markdown parser. Without a ``Scope`` in its env, tags stay raw HTML."""


def parse(
    source: str, scope: Scope, references: Mapping[str, Any] | None = None
) -> list[Token]:
    """Parse markdown with components, nested ones included."""
    env: dict[str, Any] = {_SCOPE: scope, "references": dict(references or {})}
    tokens = MD.parse(source, env)
    # After the outer parse, so nested content sees every link reference of the page.
    for token in tokens:
        if token.type != TOKEN:
            continue
        component: Component = token.meta[TOKEN]
        if _uses_body(component.name, scope):
            inner = replace(scope, offset=scope.offset + component.first_line)
            component.tokens = parse(component.text, inner, env["references"])
    return tokens


def _uses_body(name: str, scope: Scope) -> bool:
    try:
        return scope.library.uses_body(name)
    except Exception as err:
        what = f"component {_template(name)!r}"
        raise render_error(scope.library.env, err, what, scope.page_url) from err


# ---- rendering -------------------------------------------------------------


class Attrs(dict[str, str | bool]):
    """``attrs`` in a component template.

    The build's environment looks names up in it as keys only, so ``attrs.items`` is
    the attribute ``items`` or undefined, never the dict method.
    """


_ACTIVE: ContextVar[jinja2.Environment | None] = ContextVar(
    "deedum_environment", default=None
)


@contextmanager
def active(env: jinja2.Environment) -> Generator[None]:
    """Make ``page.body`` render its components in ``env`` for the duration."""
    reset = _ACTIVE.set(env)
    try:
        yield
    finally:
        _ACTIVE.reset(reset)


def render_tokens(
    tokens: Sequence[Token], page: Page, env: jinja2.Environment
) -> Markup:
    """HTML of markdown ``tokens`` of ``page``, components rendered in ``env``."""
    with active(env):
        out = MD.renderer.render(tokens, MD.options, {_TARGET: (env, page)})
    return Markup(out)  # noqa: S704 -- owner-authored markdown, autoescaped components


def _render_component(component: Component, page: Page, env: jinja2.Environment) -> str:
    name = _template(component.name)
    context: dict[str, Any] = {
        "attrs": Attrs(component.attrs),
        "text": component.text,
        "page": page,
    }
    try:
        # Left out when the template never mentions it: the content was not parsed.
        if component.tokens is not None:
            context["body"] = render_tokens(component.tokens, page, env)
        return env.get_template(name).render(context)
    except RenderError:
        raise  # a component inside this one, already named
    except Exception as err:
        raise render_error(env, err, f"component {name!r}", page.url) from err


@dataclass
class _Bodies:
    """Page bodies of one environment, by ``id(page)``; pages are kept alive."""

    done: dict[int, tuple[Page, Markup]] = field(default_factory=dict)
    rendering: set[tuple[str, int]] = field(default_factory=set)
    """The (part, ``id(page)``) being rendered right now."""


_BODIES: WeakKeyDictionary[jinja2.Environment, _Bodies] = WeakKeyDictionary()


@contextmanager
def no_cycle(env: jinja2.Environment, page: Page, part: str) -> Generator[None]:
    """Refuse to render ``part`` of ``page`` again from inside that rendering."""
    rendering = _BODIES.setdefault(env, _Bodies()).rendering
    key = (part, id(page))
    if key in rendering:
        msg = f"it reads the {part} of page {page.url!r} while rendering the {part}"
        raise DeedumError(msg)
    rendering.add(key)
    try:
        yield
    finally:
        rendering.discard(key)


def _not_text(*_args: object, **_kwargs: object) -> NoReturn:
    msg = (
        "this page body holds components, which are rendered during the build: "
        "it cannot be used as text yet"
    )
    raise DeedumError(
        msg,
        hint="read page.body in a template, App.context() or App.after_build(), "
        "or use page.source",
    )


class UnrenderedBody:
    """The body of a page with components, until an environment is active.

    ``Page.body`` swaps it for the rendered HTML during a build. Any use as text
    raises, so it can never end up in the output as an empty or raw string.
    """

    def __init__(self, tokens: list[Token]) -> None:
        """Keep the parsed markdown."""
        self._tokens = tokens

    def resolve(self, page: Page) -> Markup | UnrenderedBody:
        """The HTML of ``page`` in the active environment, or self without one."""
        env = _ACTIVE.get()
        if env is None:
            return self
        bodies = _BODIES.setdefault(env, _Bodies())
        key = id(page)
        if key in bodies.done:
            return bodies.done[key][1]
        with no_cycle(env, page, "body"):
            rendered = render_tokens(self._tokens, page, env)
        bodies.done[key] = (page, rendered)
        return rendered

    def __eq__(self, other: object) -> bool:
        """Equal when the markdown is, so two loads of a page stay equal."""
        if not isinstance(other, UnrenderedBody):
            return NotImplemented
        return self._tokens == other._tokens

    __hash__ = None

    def __bool__(self) -> bool:
        """True: there is content, at least a component."""
        return True

    def __repr__(self) -> str:
        """Safe to print in a debugger."""
        return "<body with components, not rendered yet>"

    def __getattr__(self, name: str) -> Any:
        """Refuse string methods; any other name is a plain AttributeError."""
        if not name.startswith("_") and hasattr(Markup, name):
            _not_text()
        raise AttributeError(name)

    __str__ = __html__ = __format__ = _not_text
    __len__ = __iter__ = __contains__ = __getitem__ = _not_text
    __add__ = __radd__ = __mul__ = __rmul__ = __mod__ = _not_text
    __lt__ = __le__ = __gt__ = __ge__ = _not_text
