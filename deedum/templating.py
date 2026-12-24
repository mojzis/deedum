"""Jinja plumbing shared by page and component rendering: loaders and errors."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import jinja2

from deedum.errors import DeedumError, RenderError

if TYPE_CHECKING:
    from deedum.site import Site

_BUILTIN_DIR = Path(__file__).parent / "templates"


def builtin_loader() -> jinja2.FileSystemLoader:
    """The templates deedum ships."""
    return jinja2.FileSystemLoader(_BUILTIN_DIR)


def template_loader(site: Site) -> jinja2.BaseLoader:
    """Target templates, then built-ins, then the ``builtin/`` prefix (0005)."""
    return jinja2.ChoiceLoader(
        [
            jinja2.FileSystemLoader(site.root / site.templates),
            builtin_loader(),
            jinja2.PrefixLoader({"builtin": builtin_loader()}),
        ]
    )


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


def render_error(
    env: jinja2.Environment, err: Exception, what: str, page_url: str
) -> RenderError:
    """A RenderError saying ``what`` failed for which page, why and where.

    The hint of a DeedumError raised inside the template is kept.
    """
    where = _location(env, err)
    detail = f" ({where})" if where else ""
    expected = isinstance(err, (jinja2.TemplateError, DeedumError))
    why = str(err) if expected else f"{type(err).__name__}: {err}"
    msg = f"cannot render {what} for page {page_url!r}: {why}{detail}"
    return RenderError(msg, hint=err.hint if isinstance(err, DeedumError) else None)
