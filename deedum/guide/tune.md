Reference. Never auto-selected.

## Config keys

In `deedum.toml`, or `[tool.deedum]` in `pyproject.toml` (not both).
Precedence: flag, then `DEEDUM_BASE_URL` / `DEEDUM_BASE_PATH`, then the file.

| key | meaning |
| --- | --- |
| `title` | site title, required |
| `base_url` | `https://host[:port]`, required |
| `base_path` | path prefix, `/` by default |
| `description` | default meta description |
| `lang` | default language, `en` |
| `author` | site author |
| `image` | default social image, a path under `static/` |
| `favicon` | square PNG (512 px or more) or SVG; makes the icon set |
| `theme_color` | `#rgb` or `#rrggbb`, for the web manifest |
| `twitter` | handle for twitter:site |
| `analytics` | Plausible domain |
| `head_extra` | raw HTML added to every head (trusted) |
| `relative_links` | page-relative links, true or false |
| `feeds` | collection names that get `<name>/feed.xml` |
| `llms` | write `llms.txt`, `llms-full.txt` and `index.md` siblings |
| `robots_extra_sitemaps` | more absolute sitemap URLs for robots.txt |
| `content`, `templates`, `static`, `data` | folder names, relative to the config |
| `out` | output folder, `_site` |
| `app` | `module:Class` of a `deedum.App` subclass |
| `allow_tracked_out` | let the build clear an output folder holding tracked files |
| `hash_assets` | `url()` links static CSS/JS by a content-hashed name, true by default |

## Commands

| command | does |
| --- | --- |
| `deedum build` | build the site; `--check` lints the output afterwards |
| `deedum check [DIR]` | lint built HTML; `--strict` fails on warnings too |
| `deedum layout [DIR]` | render built pages in Chromium: screenshots and layout bugs; `-w` widths, `--only` globs, `--shots` folder, `--shot-width` (400), `--strict` |
| `deedum shot PAGE` | screenshot one page at full size: `-s` element, `--clip X,Y,W,H` region, `--scale 2`, `-w` widths (repeatable) |
| `deedum shot --image NAME` | screenshot every element showing image NAME (`<img>` or CSS background) on every page whose HTML names it, at each `-w` |
| `deedum extras DIR` | add sitemap, robots, icons to a folder something else built |
| `deedum init [DIR]` | scaffold config, home page, template override, Pages workflow |
| `deedum new COLLECTION TITLE` | create a content entry; `--slug` overrides the file name |
| `deedum serve` | build to temp folders, serve on 127.0.0.1, rebuild on change |
| `deedum guide` | print these pages |

`check` levels: errors are a broken link or asset, a link outside the base path,
leftover `{{` or `{%`, a missing or empty `<title>`, a missing canonical. Warnings are
a missing meta description and a missing `og:image`. Pages with a robots noindex meta
get no metadata findings. Own-origin absolute URLs are not checked.

`layout` levels: errors are content spilling out of a box whose overflow is visible,
a page wider than the viewport, a broken image, a failed request to the site itself
and a script error. Warnings are text over text, console errors and failed requests
to other sites, `upscaled-image` (a photo shown more than 1.25x bigger than its
file, in CSS px) and `cropped-image` (an `object-fit: cover` image or a
`background-size: cover` background showing under half of the photo). Boxes under
48 px and SVGs are not photos. Elements inside `data-deedum-ignore` are skipped, and so is overflow
an element clips or scrolls. Screenshots go to a temp folder per site (or `--shots`,
which must be new, empty or made by deedum, since it is cleared each run):
`WIDTH/<page>.png` for the whole page, scaled down to `--shot-width` (the report
says when), `WIDTH/<page>-N.png` for finding N at full size. `shot` adds
`zoom/WIDTH/<page>-N.png` to the same folder; the next `layout` run clears them. A finding
seen on several pages is printed once with a count.

`serve` binds `127.0.0.1` only, builds with `base_url = http://localhost:PORT`, never
touches the configured `out` folder, and ignores changes under dot-folders,
`__pycache__`, `node_modules`, `out` and `*~` files.

## Exit codes

- 0: ok
- 1: content, render or app-hook failure; `check` or `layout` found errors;
  `links --strict` found warnings;
  `layout` without Playwright or Chromium; `new` target exists;
  `serve` port in use
- 2: config error: bad config, bad `app`, a refused output, extras or check folder,
  a bad collection or slug for `new`
- 130: interrupted

stderr carries `error: <what>` and `hint: <what to do>`.

## Template names

Lookup order: the site's `templates/`, then the built-ins, then the built-ins under
the `builtin/` prefix.

- built-ins: `deedum/head.html`, `deedum/base.html`, `deedum/favicon_links.html`,
  `page.html`, `slides.html`, `404.html`, `_components/terminal.html`,
  `_components/callout.html`
- `slides.html` turns a page into a deck: `---` splits slides, `Note:` starts notes;
  restyle by extending `builtin/slides.html` and adding CSS in its `style` block
- `<collection>.html` is the default template for pages in that collection
- an override extends the original as `{% extends "builtin/deedum/head.html" %}`

## Components

`<name ...>` in markdown is a component when `_components/<name>.html` exists in the
site's templates folder or among the built-ins. `<name>` matches `[a-z][a-z0-9-]*`. No
config. Any other tag stays raw HTML, without a warning.

| built-in | attributes | content |
| --- | --- | --- |
| `terminal` | `title`, optional, shown in the window's bar | shown exactly as written |
| `callout` | `type`: `note` (default), `tip` or `warning`, anything else fails; `title`, optional: without one, or with only spaces, it shows `Note`, `Tip` or `Warning` | markdown |

Raw `<terminal>` or `<callout>` tags in an existing site are components now.

Syntax:

- three forms: content on its own lines, `<name>on one line</name>`, `<name />`
- the opening tag starts its line, indented by at most 3 spaces, and is complete on that
  line; a tag inside a sentence or indented further is not a component
- attributes: `key="v"`, `key='v'`, or a bare `key` (true); no spaces around `=`
- nothing follows `</name>` or `<name />` on its line
- in a list item or quote, the closing tag is inside that same item or quote
- the first `</name>` ends the component: none inside one of the same name; different
  names nest
- a malformed or unclosed tag, or text after its end, fails with file and line
- tags in code blocks and inline code are shown literally; tags inside a raw HTML block
  stay raw
- a link label defined by both the page and a component: the page's definition wins

Template variables:

- `attrs`: the attributes. Optional ones need a default,
  `{{ attrs.title|default("") }}`. It has keys and no methods: `attrs.get(...)` fails.
- `text` (plain, escaped), `body` (rendered markdown), `page` (the page with the tag)
- all globals and filters; `App.context()` variables are not available
- `{{ fail("message") }}`, in every template: stops the build, naming template and page.
  `App.globals()` may not define `fail`.

Replace a built-in with a file of the same name in your own `_components/`, or start that
file with `{% extends "builtin/_components/callout.html" %}` and override its one block,
`title`. Root classes: `deedum-terminal`, `deedum-callout`. A bare `title` (no value) on
either fails the build.

Where they show:

- slides and speaker notes too: `---`, `# x` and `Note:` inside a component do not split
  the slide or start notes. Content too tall for a slide is cut.
- the Atom feed has them rendered; `index.md` siblings and `llms-full.txt` keep the tags
  as written
- layout: put them in a block or column container; beside another one in a flex row a
  callout can get very narrow

## Safety

- Loading `app` runs that Python file: it is trusted code.
- `build` refuses `.git`, symlinks, the home folder, the site root and source folders.
- `extras` refuses a symlinked or `.git` folder and any symlinked target.
- `init` and `new` never overwrite, delete or write through a symlink.
- `check` never follows symlinks.
- `layout` serves the folder on 127.0.0.1 only. Pages load what they link to,
  external fonts and scripts included, so it needs the network for those.
- `check DIR` with no config uses `--base-path` or `/` and ignores `DEEDUM_BASE_PATH`; with a config, env and flags apply as in `build`.
- `check`'s page count includes `404.html`; it is linted for links but exempt from metadata rules.
- `extras` scans only lowercase `*.html`; `.HTML` files are not listed in the sitemap.

next: `uv run deedum build`
