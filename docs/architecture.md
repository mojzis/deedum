# Architecture

## Overview

A library with a thin CLI on top (decision 0001). The convention build (`deedum build`)
is a client of the same API a hand-written build script uses.

## Components

- **config**: reads `deedum.toml` / `[tool.deedum]`, applies env and flag overrides,
  validates. Produces a `Site`.
- **site**: `Site` (settings plus `url()` / `absolute()`), `Page`.
- **content**: loads `content/**/*.md` into pages (frontmatter, markdown, title and
  description fallbacks), collections, data files; `split_slides` cuts a page's
  markdown into slides and speaker notes.
- **components**: tag components (decision 0022). The markdown parser with its block
  rule, component lookup, and rendering of `_components/<name>.html` when `page.body` is
  read, or the `slides` filter used, during a build. `terminal` and `callout` ship in
  `deedum/templates/_components/`.
- **templating**: what `render` and `components` share: the template loaders and the
  `RenderError` message.
- **render**: the Jinja environment (target templates before built-ins) and the
  built-in templates under `deedum/templates/deedum/`. Registers the `slides` filter
  and the template global `fail()`; `slides.html` is the built-in deck (decision 0017).
- **builder**: `Builder(site, out)`: output safety, render, copy static (plus hashed
  CSS/JS copies), record pages, `finish()` writes the extras.
- **assets**: content-hashed names for static CSS/JS; `AssetNames` backs the hashing
  in the template `url()` (decision 0018).
- **extras**: one module per output: sitemap, robots, favicons, feeds, llms, 404.
- **app**: `deedum.App`, the hooks the convention build calls, and `build()`.
- **foreign**: `write_extras`, the engine of `deedum extras <dir>`.
- **check**: `check_folder`, lints a built folder (links, leftover template syntax,
  head metadata); shares the HTML walk with `foreign`.
- **links**: `link_graph`, the link graph of a built folder: body vs nav links, depth
  from home, orphan/unreachable/deep/dead-end warnings, JSON and a standalone
  `links.html` drawing (decision 0020).
- **layout**: `check_layout`, `zoom` and `shoot_image` (`deedum shot`), render a built folder in headless Chromium
  (Playwright, the `layout` extra): screenshots per page and width, and the findings
  of `layout.js`, which runs in the page (decision 0019).
- **scaffold**: `init_site` and `new_entry`, the only writers into a user's source
  tree; exclusive create, never through a symlink.
- **serve**: builds into temp folders, serves the newest good build on `127.0.0.1`
  with stdlib `http.server`, rebuilds on `watchfiles` events.
- **cli**: typer router (`build`, `check`, `links`, `layout`, `shot`, `extras`, `init`, `new`, `serve`, `guide`);
  each command calls one function above. `deedum guide` prints the agent pages shipped
  in `deedum/guide/`.

- **examples/demo**: a small site using every feature, both built-in components and one
  of its own (`card`) included; built by the tests with a frozen `now` and the bar for
  `check --strict` (decision 0016).

## Flows

`deedum build`: config → `App.load_pages()` → `Builder.render` per page → copy static →
`finish()` (extras) → `App.after_build()` → optional check.

Components in that flow: `load_pages` parses the tags and fails on mistakes, before the
`Builder` clears the output → from the first `App.context()` to `after_build()` the
builder's environment is active, and the first read of a `page.body` renders its
components, once per page. A deck's `page | slides` parses `page.source` again with the
same rule, splits the tokens and renders each slide's body and notes through the same
`render_tokens`.

`deedum extras <dir>`: config → scan HTML in `<dir>` → sitemap, robots, favicons,
`.nojekyll`.

`deedum check [dir]`: config (optional with a dir) → walk `*.html` below the folder →
per page: links, leftover `{{`/`{%`, head metadata → findings, exit 1 on errors
(`--strict`: on warnings too). `deedum build --check` runs it on the build's output.

`deedum layout [dir]`: prepare the screenshot folder → serve the folder on
`127.0.0.1` (serve's resolver, no build) → launch Chromium → per width, per page: new
context at that viewport, load, wait for fonts, full-page shot, run `layout.js`,
crop each finding with its element outlined; page, console and network events become
findings too → exit 1 on errors (`--strict`: on warnings too).

`deedum serve`: bind `127.0.0.1:<port>` → `load_site` with `base_url` localhost →
build into `deedum-serve-*` temp folder → serve it; on a `watchfiles` batch, rebuild
into a new folder and switch only on success (keep current and previous, delete the
rest and all on exit).
