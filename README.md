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
  `page.html`, `slides.html`, `404.html`, `_components/terminal.html` and
  `_components/callout.html`
- a page in the collection `blog` uses `blog.html` when you have one, else `page.html`
- an override reaches the original through the prefix:
  `{% extends "builtin/deedum/head.html" %}`, then override a block such as `meta`
  and call `{{ super() }}`

Templates see `site`, `page`, `url()`, `absolute()`, `collections`, `data`, `now` and
`fail()`, which stops the build with a message.

Cache busting: link stylesheets and scripts through `url()`, as in
`{{ url('style.css') }}`. For a `.css` or `.js` file in `static/` it returns
`style.<hash>.css`, a name that changes with the file's content, and the build writes
that copy next to the original, so browsers never keep a stale stylesheet after a
deploy. Turn it off with `hash_assets = false`.

## Components

A component is a tag in markdown that a template renders. deedum ships two, `terminal`
and `callout`:

```markdown
<callout type="tip" title="Try it">
The content is **markdown**, and can hold another component:

<terminal title="shell">
$ uv run deedum build
</terminal>
</callout>
```

- `terminal` shows its content exactly as written, in a terminal window. `title` is
  optional and appears in the window's bar.
- `callout` is a bordered note around markdown. `type` is `note` (default), `tip` or
  `warning`; any other value fails the build. `title` is optional: without one, or with
  only spaces, the first line is `Note`, `Tip` or `Warning`.

### Your own component

Add a template to `_components/` in your templates folder. There is no config and no
registration: the file name is the tag name, and must match `[a-z][a-z0-9-]*`.

```html
{# templates/_components/pull-quote.html #}
<figure class="pull-quote">
<blockquote>{{ body }}</blockquote>
{% if attrs.by|default("") %}<figcaption>{{ attrs.by }}</figcaption>{% endif %}
</figure>
```

Then use it in any markdown page; `by` is optional:

```markdown
<pull-quote by="Ada">
Small sites need *small* tools.
</pull-quote>
```

A component template sees:

- `attrs`: the attributes of the tag. An optional one needs a default, as in
  `{{ attrs.title|default("") }}`; reading a missing one without it fails the build.
  `attrs` has keys and no methods, so `attrs.get("title")` fails.
- `body`: the content rendered as markdown
- `text`: the content as plain text, escaped
- `page`: the page the tag is on
- every global and filter, such as `url()`, and those your `App` adds. Variables from
  `App.context()` are not available.

`{{ fail("message") }}` stops the build with that message and names the template and the
page, for example on a wrong attribute. It works in every template, and `App.globals()`
may not define a `fail` of its own.

To replace a built-in, put a file of the same name in your own `_components/`. To change
only its title, extend the original in that file and override its one block, `title`:

```html
{% extends "builtin/_components/callout.html" %}
{% block title %}→ {{ super() }}{% endblock %}
```

For CSS, the root elements have the classes `deedum-terminal` and `deedum-callout`. A
`title` without a value (`<callout title>`) fails the build on both.

### Writing the tags

Three forms: content on its own lines, `<callout>all on one line</callout>`, and
`<pull-quote />` without content.

- The opening tag starts its line, indented by at most 3 spaces, and is complete on that
  line. A tag inside a sentence, or indented further, is not a component.
- Attribute values are quoted, with no spaces around `=`. A name alone is true.
- Nothing follows `</name>` or `<name />` on its line.
- In a list item or a quote, the closing tag is inside that same item or quote.
- The first `</name>` ends the component, so a component cannot hold one of the same
  name. Different names nest.
- A malformed or unclosed tag, or text after its end, fails the build with the file and
  line.
- Tags in code blocks and inline code are shown literally. Tags inside a raw HTML block
  (a `<div>`, say) stay raw.
- A tag with no template of that name stays raw HTML, without a warning. On the other
  hand, raw `<terminal>` or `<callout>` tags in an existing site are now components.
- When the page and a component define the same link label (`[a]: /x`), the page's
  definition wins.

Components are rendered in the pages and in the Atom feed. `index.md` siblings and
`llms-full.txt` keep the tags as written. They also work in [slides](#slides) and speaker
notes, where a `---`, `# heading` or `Note:` inside one neither splits the slide nor
starts the notes.

Put components in a block or a column container: beside another one in a flex row, a
callout can get very narrow.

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

[Components](#components) work here too. Content too tall for its slide is cut, so keep a
terminal short.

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
with a feed, pages made from data by an `App`, a head override, a `new` template,
`llms.txt`, both built-in components (one in its slide deck) and a component of its own,
[`card`](examples/demo/templates/_components/card.html). Try it from this repository:

```sh
uv run deedum build --config examples/demo/deedum.toml --check
uv run deedum check examples/demo/_site --config examples/demo/deedum.toml --strict
uv run deedum layout --config examples/demo/deedum.toml -w 375 -w 1280
```
