Configured here. Pick the way in that fits, take the first that applies.

1. **No Python of your own:** `uv run deedum build`. Folder conventions only.
   Add `--out DIR`, `--base-url URL`, `--base-path /p/`, `--config FILE` when needed.
2. **Pages from data, filters, a post-build step:** set `app = "module:Class"` in the
   config, where the class subclasses `deedum.App` and lives in a file under the site
   root. Override any of `load_pages`, `context`, `filters`, `globals`, `after_build`.
   `self.page("people/ann/", title="Ann")` builds a page for `load_pages` to return.
   Then run `uv run deedum build` as before.
3. **Full control:** the Python API. `deedum.load_site(Path("."))`,
   `deedum.Builder(site)`, `builder.render(template, path)`,
   `builder.copy_static()`, `builder.finish()`.
4. **A folder something else built:** `uv run deedum extras DIR` adds the sitemap,
   robots.txt, favicons and `.nojekyll`. It skips files that already exist; add
   `--overwrite` to replace them (after content changes, rerun with `--overwrite`).
   It never edits your HTML.

5. **Day to day:**
   - `uv run deedum new COLLECTION "Title"` creates `content/COLLECTION/<slug>.md`
     with the title and today's date. It refuses to overwrite. A template at
     `templates/new/COLLECTION.md` replaces the default body; it gets `title`, `date`,
     `slug` and `collection`, and should write the title as `{{ title | tojson }}`.
   - `uv run deedum serve [--port 8000]` builds into temp folders, serves
     `http://localhost:PORT` and rebuilds on every change. A broken edit prints
     `error:` and the last good build keeps being served. Ctrl-C stops it.
   - Any file written inside the site root (e.g. serve's own output redirected
     into the site folder) triggers a rebuild and can loop. Keep logs outside the root.
   - `uv run deedum check [DIR]` lints built HTML: broken links, links outside the
     base path, leftover `{{`/`{%`, a missing title or canonical are errors (exit 1);
     a missing description or og:image are warnings (exit 0, `--strict` makes them
     exit 1). `deedum build --check` runs it after the build.
   - `uv run deedum links [DIR]` maps which built page links to which. Links in
     `<nav>`, and in a page-level `<header>`/`<footer>`, count as nav; all others as
     body links. It prints a table (fewest body links in first: where linking is
     thin) and warnings: orphan (nothing links here), unreachable from home, deep
     (more than `--max-depth` 3 clicks), dead end (the body links nowhere). Noindex
     pages are skipped. `--json` for the whole graph, `--html FILE` for a page that
     draws it. When: after adding pages or sections, and when asked how a site
     hangs together. Fix a warning with a link in the page text, not in the nav.
   - `uv run deedum layout [DIR]` opens every built page in headless Chromium at a
     phone width (375 px; add `-w 1280` for desktop), saves full-page screenshots and
     reports what the browser can see is wrong: text spilling out of its box, a page
     that scrolls sideways, text drawn over text, images, files or scripts that fail,
     photos shown bigger than their file (blurry) or cover-cropped to under half.
     Each finding has a cropped screenshot with the element outlined: look at it.
     Page screenshots are kept small (scaled to 400 px wide, `--shot-width`) for an
     overview; to look closer, `uv run deedum shot PAGE -w WIDTH` takes one at full
     size: `-s SELECTOR` (copy it from a finding) for one element, `--clip X,Y,W,H`
     for a region in page px, `--scale 2` for sharper text. Start small, zoom only
     where something looks wrong.
     After putting a photo on a page, look at it where it is shown, on a phone and a
     desktop: `uv run deedum shot --image NAME -w 375 -w 1440` shoots every place it
     appears. Check the subject is in frame (faces, heads not cut off) and it is sharp;
     a crop that works on one width can fail on the other.
     Needs `deedum[layout]` and `uv run playwright install chromium` once.
     When: after changing templates or CSS, after adding a new kind of page, block
     or wide content (tables, long URLs, code), and before a deploy that changes how
     the site looks. Not after every content edit and not in a commit hook: it takes
     a few seconds a page-width. `--only 'blog/*'` narrows it to the pages you touched.
     A finding that is on purpose gets `data-deedum-ignore` on its element; a real one
     gets fixed in the CSS.
   - `uv run deedum init` scaffolds a new site, including a GitHub Pages workflow.
   - A slide deck is a page with `template: slides.html`: a `---` line (blank line
     before it) starts a slide, a paragraph starting `Note:` starts speaker notes.
   - A component is a tag in markdown rendered by a template:
     `<callout type="tip" title="Try it">`, the content on the next lines, then
     `</callout>`. Also `<callout>on one line</callout>` and `<name />`.
     Built in: `terminal` (optional `title`; shows its content exactly) and `callout`
     (`type` is `note`, the default, `tip` or `warning`, anything else fails; optional
     `title`, else, or when only spaces, it shows `Note`, `Tip` or `Warning`; the
     content is markdown).
     The opening tag starts its line (at most 3 spaces before it) and is complete on
     it; values are quoted, no spaces around `=`; nothing follows `</name>` or
     `<name />` on its line; in a list item or quote, close it inside that item or
     quote. A tag inside a sentence or indented further is not a component. The first
     `</name>` ends it: no component inside one of the same name, other names nest.
     Your own: add `_components/<name>.html` to the templates folder (`<name>` matches
     `[a-z][a-z0-9-]*`; no config). It gets `attrs`, `text` (plain, escaped), `body`
     (rendered markdown), `page`, and all globals and filters, but no `App.context()`
     variables. Optional attributes need a default: `{{ attrs.title|default("") }}`.
     `attrs` has keys and no methods, so `attrs.get(...)` fails.
     A file named like a built-in replaces it; to keep the original, start it with
     `{% extends "builtin/_components/callout.html" %}` and override its one block,
     `title`. Root classes for CSS: `deedum-terminal`, `deedum-callout`. A bare
     `title` without a value fails the build on both.
     On an error: `<file>:<line>: <tag> ...` is a malformed or unclosed tag, or text
     after its end: fix that line. An error naming a `_components/` template and a page
     is a wrong or missing attribute on that page, or a bug in the template. A tag that
     shows up raw in the HTML has no template of that name, or does not start its line
     (it is in a sentence, or indented 4 or more spaces), or sits inside a raw HTML block
     such as a `<div>`: there, a blank line after the `<div>` line fixes it.

Reading the result of `build`: three lines on stdout, `pages N`, `static N`,
`extras N: paths`. Errors go to stderr as `error: ...` with an optional `hint: ...`.

If it fails, fix the cause named in the message. A hook failure names the hook
(`app hook 'load_pages' ...`); fix that method.

Do not:

- retry with `--force-clear` to get past a tracked-files refusal unless the output
  folder is meant to be committed.
- delete `_site/` by hand to "fix" a build: the build clears it itself.
- pass `--strict` to make `check` pass: fix the warning (add a description or an
  `image`) instead.
- pass `--overwrite` to `extras` without reading what it lists as skipped.
- add `data-deedum-ignore` to make `layout` pass: open the crop first; only overflow
  that is meant (a decoration, a peeking carousel) gets ignored.

Exit codes, every config key and the template names: `uv run deedum guide tune`.

next: `uv run deedum build`
