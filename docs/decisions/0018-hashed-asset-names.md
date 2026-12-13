# 0018 Content-hashed names for CSS and JS

Date: 2026-12-14
Status: accepted

## Context

Kelly's site (a deedum site on Cloudflare Pages) served a stale stylesheet after a
deploy: browsers kept the cached `style.css`. The user wants deedum to fix this for
every site, with a new file name per change rather than a `?v=` query
(ideas: `projects/deedum/ideas/cache-busting.md`). The constitution listed hashing
under the non-goal "asset pipelines"; this decision narrows that non-goal.

## Decision

- On by default, `hash_assets = false` turns it off.
- `copy_static` writes every `.css` and `.js` file twice: under its own name and as
  `name.<hash>.ext`, the first 10 hex digits of the SHA-256 of its content. Unchanged
  files keep their name and stay cached.
- The template `url()` returns the hashed name when the path is a regular file under
  the static folder with one of those suffixes. Sites that already write
  `{{ url('style.css') }}` get it with no template change. The hash is read from the
  source file, so it does not matter whether pages render before or after
  `copy_static`.
- No rewriting of built HTML. A hand-written `href="/style.css"` keeps working, it
  just is not cache-busted; `deedum extras` on foreign HTML does nothing here.
- The original file stays in the output, so links that bypass `url()` and old cached
  pages that still name it do not break.
- `url(...)` and `@import` inside CSS are not rewritten. Relative `url()` references
  still work because the hashed copy sits next to the original.
- No `_headers` file: `Cache-Control: immutable` for hashed names is host-specific and
  left to the site's own static files.

## Consequences

- A hashed copy that collides with an existing static file fails the build with the
  usual clash error.
- `Site.url()` in Python is unchanged; only the template global hashes.
