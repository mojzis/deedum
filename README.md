# deedum

deedum builds a small static website from a folder of markdown files, or from a few
lines of Python, and does the boring parts for you: the full `<head>` (title,
description, canonical, social tags, icons), a sitemap, a robots file, feeds and
files for language models. It is meant for sites that live on GitHub Pages or any
plain file host. It installs from git; there is no PyPI release.

What a build writes:

- one `index.html` per page, with a complete head
- `sitemap.xml`, `robots.txt`, `404.html` and `.nojekyll`
- `favicon.ico`, `favicon.svg`, `apple-touch-icon.png`, `icon-192.png`,
  `icon-512.png` and `site.webmanifest`, made from one `favicon` source
- an Atom feed per collection named in `feeds`, as `<name>/feed.xml`
- with `llms = true`: `llms.txt`, `llms-full.txt` and an `index.md` next to every
  `index.html`
- the files of your `static/` folder, copied as they are

## Install and first run

```sh
uvx --from git+https://github.com/mojzis/deedum deedum guide
```

or, inside a uv project:

```sh
uv add git+https://github.com/mojzis/deedum
uv run deedum init
uv run deedum build --check
```

`deedum init` writes a config, a home page, a template override and a GitHub Pages
workflow. `deedum build` writes the site into `_site/`. `--check` lints it afterwards.

## The three ways in

### 1. Convention build

No Python of your own. A folder tree plus a config:

```text
deedum.toml
content/index.md          -> /
content/about.md          -> /about/
content/blog/hello.md     -> /blog/hello/
static/                   -> copied as they are
```

```toml
title = "My site"
base_url = "https://example.org"
```

```sh
uv run deedum build
```

Frontmatter (`title`, `description`, `date`, `updated`, `slug`, `draft`, `image`,
`noindex`, `lang`, `template`) is optional. Files and folders starting with `_` or `.`
are skipped.

### 2. An `App` subclass

Set `app = "module:Class"` in the config. The module is a Python file under the site
root. Override any of `load_pages`, `context`, `filters`, `globals` and `after_build`:

```python
import deedum


class MyApp(deedum.App):
    def load_pages(self):
        pages = super().load_pages()
        for person in self.data["people"]:
            pages.append(self.page(f"people/{person['slug']}/", title=person["name"]))
        return pages
```

The class runs as trusted code, then `uv run deedum build` works as before.

### 3. The Python API

Full control, no config file needed beyond the `Site` values:

```python
from pathlib import Path

import deedum

site = deedum.load_site(Path("."))
pages = deedum.load_pages(site)
builder = deedum.Builder(
    site,
    collections=deedum.build_collections(pages),
    data=deedum.load_data(site),
    pages=pages,  # only `languages` needs it: url() finds translations in it
)
for page in pages:
    builder.render(page.template, page.url, page=page)
builder.copy_static()
report = builder.finish()
print(report.pages, report.extras)
print(deedum.head_tags(site, pages[0]))
```

`render` writes one page, `copy_static` copies the static folder, `finish` writes the
404 page, sitemap, robots file, icons, feeds and llms files. `head_tags` returns the
documented head tags for a page, to paste into a page you render yourself.

## `deedum extras`

A side door, not a fourth way in: `uv run deedum extras DIR` adds the sitemap, robots
file, icons and `.nojekyll` to a folder some other tool built. It never edits your
HTML and skips files that exist; `--overwrite` replaces them.

## Commands

- `deedum build [--out DIR] [--check]` builds the site and prints `pages`, `static` and `extras` lines
- `deedum check [DIR] [--strict]` lints built HTML: links, leftover template syntax, head metadata
- `deedum links [DIR] [--json] [--html FILE] [--max-depth 3] [--strict]` maps which page links to which and warns about orphans, unreachable, deep pages and dead ends
- `deedum layout [DIR] [-w 375] [--only GLOB] [--shots DIR] [--shot-width 400] [--strict]` opens the built pages in headless Chromium, saves screenshots and reports layout bugs
- `deedum shot PAGE [-w 375] [-s SELECTOR | --clip X,Y,W,H] [--scale 2]` takes one full-size screenshot of a page, element or region; `deedum shot --image NAME [-w 375 -w 1440]` shoots every place an image is shown, on every page and width
- `deedum extras DIR [--overwrite]` adds sitemap, robots, icons to a folder
- `deedum init [DIR]` scaffolds config, home page, template override and Pages workflow
- `deedum new COLLECTION TITLE [--slug S]` creates `content/COLLECTION/<slug>.md` with today's date
- `deedum serve [--port N]` builds to temp folders, serves on `127.0.0.1` and rebuilds on change
- `deedum guide [setup|use|tune]` prints instructions for an agent about to use deedum

`build`, `check`, `extras`, `links`, `layout`, `shot`, `new` and `serve` take `--config FILE`; `build`,
`check` and `extras` also take `--base-url` and `--base-path`, `links`, `layout` and `shot`
take `--base-path`.

## Config reference

Keys live in `deedum.toml`, or in a `[tool.deedum]` table of `pyproject.toml` (not
both). An unknown key is an error with a suggestion.

| key | type | default | meaning |
| --- | --- | --- | --- |
| `title` | string | required | site title |
| `base_url` | string | required | `https://host[:port]`, no path |
| `base_path` | string | `/` | path prefix, for a project site such as `/repo/` |
| `description` | string | empty | default meta description |
| `lang` | string | `en` | default page language |
| `languages` | array of strings | `[]` | every language of the site, `lang` included; see [Languages](#languages) |
| `author` | string | empty | site author |
| `image` | string | empty | default social image, a path under `static/` |
| `favicon` | string | empty | square PNG (512 px or more) or SVG; makes the icon set |
| `theme_color` | string | `#ffffff` | `#rgb` or `#rrggbb`, for the web manifest |
| `twitter` | string | empty | handle for `twitter:site` |
| `analytics` | string | empty | Plausible domain; adds its script to every head |
| `head_extra` | string | empty | raw HTML added to every head (trusted) |
| `relative_links` | boolean | `false` | page-relative instead of root-relative links |
| `feeds` | array of strings | `[]` | collection names that get `<name>/feed.xml` |
| `llms` | boolean | `false` | write `llms.txt`, `llms-full.txt` and `index.md` siblings |
| `robots_extra_sitemaps` | array of strings | `[]` | more absolute sitemap URLs for `robots.txt` |
| `content` | string | `content` | markdown folder, relative to the config |
| `templates` | string | `templates` | template overrides folder |
| `static` | string | `static` | files copied as they are |
| `data` | string | `data` | yaml, toml or json files for templates |
| `out` | string | `_site` | output folder; the build clears it |
| `app` | string | empty | `module:Class` of a `deedum.App` subclass |
| `allow_tracked_out` | boolean | `false` | let the build clear an output folder that holds tracked files |
| `hash_assets` | boolean | `true` | copy static CSS/JS also as `name.<hash>.ext` and link that from `url()` |

Precedence for `base_url` and `base_path`: the flag (`--base-url`, `--base-path`),
then `DEEDUM_BASE_URL` / `DEEDUM_BASE_PATH`, then the file. `base_url` must come from
one of the three.

## Templates

Lookup order: your `templates/` folder, then deedum's built-ins, then the built-ins
again under the `builtin/` prefix.

- built-ins: `deedum/head.html`, `deedum/base.html`, `deedum/favicon_links.html`,
  `page.html`, `slides.html` and `404.html`
- a page in the collection `blog` uses `blog.html` when you have one, else `page.html`
- an override reaches the original through the prefix:
  `{% extends "builtin/deedum/head.html" %}`, then override a block such as `meta`
  and call `{{ super() }}`

Templates see `site`, `page`, `url()`, `absolute()`, `collections`, `data` and `now`;
with `languages` also `translation()`.

Cache busting: link stylesheets and scripts through `url()`, as in
`{{ url('style.css') }}`. For a `.css` or `.js` file in `static/` it returns
`style.<hash>.css`, a name that changes with the file's content, and the build writes
that copy next to the original, so browsers never keep a stale stylesheet after a
deploy. Turn it off with `hash_assets = false`.

## Languages

```toml
lang = "en"                # the default language, at /
languages = ["en", "cs"]   # Czech lives in content/cs/, at /cs/
```

```text
content/index.md            -> /
content/team.md             -> /team/
content/team/ann.md         -> /team/ann/
content/cs/index.md         -> /cs/
content/cs/team.md          -> /cs/lide/        (slug: lide)
content/cs/team/ann.md      -> /cs/lide/ann/
```

- A file in `content/<code>/` gets that `lang`, and the collection and template of the
  path below the language folder. The same path means the same page: `alternates` fills
  itself, so the head and the sitemap carry the full `hreflang` set, the page itself and
  `x-default` included. `alternates` in the frontmatter wins (`alternates: {}` opts out).
  Drafts are not paired; noindex pages get no `hreflang` but are still linked.
- In a language folder, the `slug` of `team.md` also renames the folder `team/`. An
  `index.md` may carry one there too, except the language's home. Files keep their
  names, so pairing never depends on the address.
- `url()` follows the language of the current page: write the default language's address,
  `url('team/ann/')`, and a Czech page links `/cs/lide/ann/`, or `/team/ann/` when there
  is no translation. `url(path, lang='en')` forces a language. `absolute()` does not
  follow, and links written in markdown stay as written.
- `translation(code)` is a link to the current page in that language, or none. A
  language switch:

  ```jinja
  {% for code in site.languages if code != page.lang %}
  <a href="{{ translation(code) or url('', lang=code) }}" hreflang="{{ code }}">{{ code }}</a>
  {% endfor %}
  ```

- `collections` holds only pages in the language of the page being rendered; a
  collection with none is an empty list. Feeds, `llms.txt` and `llms-full.txt` cover the
  default language only.
- Pages an `App` generates pair when their addresses match below the language folder
  (`tools/saw/` and `cs/tools/saw/`), or through `alternates`.

## Slides

A page with `template: slides.html` becomes a slide deck. A `---` line, with a blank
line before it, starts a new slide; the first `# heading` stays on the first slide. A
paragraph that starts with `Note:` and everything after it on that slide are speaker
notes.

```markdown
---
template: slides.html
---

# My talk

Note: welcome everyone

---

### Second slide

- a point
```

The deck is one self-contained page: arrow keys, space or a click move between slides,
`n` shows the notes, `f` goes full screen, `#3` in the URL opens slide 3, and printing
gives one slide per page (a PDF handout). Without JavaScript the slides stack. To
restyle it, override `slides.html`, extend `builtin/slides.html` and add CSS in the
`style` block after `{{ super() }}`, for example `:root{--accent:#c00;--font:Georgia}`.
The `slides` filter (`page | slides`) gives each slide's `body` and `notes` for a deck
template of your own.

## Notes

- Uppercase `.MD` and `.HTML` files are ignored: only lowercase suffixes count.
- Two outputs that claim the same path, or a file where another output needs a
  folder, fail the build and name both. The comparison is case-sensitive: `About/`
  and `about/` do not clash in deedum, but they do on a case-insensitive file system,
  so avoid names that differ only by case.
- `check` has errors and warnings. A broken link, a link outside the base path,
  leftover `{{` or `{%`, or a missing title or canonical is an error (exit 1). A
  missing description or `og:image` is a warning (exit 0); `--strict` makes warnings
  exit 1 too.
- `layout` needs the optional extra and a browser: `uv add 'deedum[layout]'`, then
  `uv run playwright install chromium` once. It serves the built folder on
  `127.0.0.1`, opens each page at each width (375 px unless `-w` says otherwise) and
  writes a full-page screenshot, scaled down to 400 px wide to stay cheap to look at,
  plus a full-size cropped, outlined one per finding. `deedum shot` zooms in on
  demand. Errors:
  content spilling out of a box, a page that scrolls sideways, broken images, failed
  requests to the site, script errors. Warnings: text over text, console errors,
  failed requests elsewhere, a photo shown more than 1.25x bigger than its file
  (blurry), a cover crop showing under half of a photo. Overflow an element clips or scrolls is fine;
  `data-deedum-ignore` skips an element and its children. Run it after template or
  CSS changes and before a deploy that changes the look, not after every edit.
- `serve` rebuilds on any change inside the site root. A file written inside the root
  (say, the server's own log) triggers another rebuild and can loop: keep logs outside
  the root. A failed rebuild keeps serving the last good build; Ctrl-C stops it and
  removes its temp folders.

## The demo

[`examples/demo/`](examples/demo/) is a small site that uses every feature: a blog
with a feed, pages made from data by an `App`, a head override, a `new` template and
`llms.txt`. Try it from this repository:

```sh
uv run deedum build --config examples/demo/deedum.toml --check
uv run deedum check examples/demo/_site --config examples/demo/deedum.toml --strict
uv run deedum layout --config examples/demo/deedum.toml -w 375 -w 1280
```
