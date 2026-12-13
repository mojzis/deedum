"""Content-hashed names for CSS and JS, so a deploy never serves a stale file.

See decision 0018. ``style.css`` is also written as ``style.<hash>.css``; the
template ``url()`` links the hashed name, so templates stay unchanged.
"""

from __future__ import annotations

import hashlib
import posixpath
from pathlib import Path

from deedum.site import _is_external, _split_suffix

HASHED_SUFFIXES = frozenset({".css", ".js"})
_DIGEST_LEN = 10


def hashed_name(rel: str, data: bytes) -> str:
    """``css/style.css`` -> ``css/style.<hash>.css``, the hash of ``data``."""
    digest = hashlib.sha256(data).hexdigest()[:_DIGEST_LEN]
    stem, ext = posixpath.splitext(rel)
    return f"{stem}.{digest}{ext}"


def is_hashed(rel: str) -> bool:
    """Whether a static file at ``rel`` gets a hashed copy."""
    return posixpath.splitext(rel)[1].lower() in HASHED_SUFFIXES


class AssetNames:
    """Map site-relative paths of static CSS/JS files to their hashed names.

    Hashes come from the source file under ``static``, so the answer does not
    depend on whether ``copy_static`` already ran. Cached per build.
    """

    def __init__(self, static: Path) -> None:
        """Look files up under ``static``."""
        self._static = static.resolve()
        self._cache: dict[str, str | None] = {}

    def _lookup(self, rel: str) -> str | None:
        if rel not in self._cache:
            file = (self._static / rel).resolve()
            ok = (
                is_hashed(rel)
                and file.is_relative_to(self._static)
                and file.is_file()
                and not (self._static / rel).is_symlink()
            )
            self._cache[rel] = hashed_name(rel, file.read_bytes()) if ok else None
        return self._cache[rel]

    def rewrite(self, path: str) -> str:
        """``path`` with a static CSS/JS file swapped for its hashed name."""
        if not path or _is_external(path):
            return path
        body, suffix = _split_suffix(path)
        rel = body.lstrip("/")
        if not rel or rel.endswith("/") or ".." in rel.split("/"):
            return path
        hashed = self._lookup(rel)
        if hashed is None:
            return path
        lead = body[: len(body) - len(rel)]
        return f"{lead}{hashed}{suffix}"
