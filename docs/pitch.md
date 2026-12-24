---
title: Tag components in markdown
pitch: Tags such as <terminal> and <callout> in a page's markdown, each rendered through a Jinja template the site can override, on pages and slides.
maturity: shaped
created: 2026-12-24
---

# Tag components in markdown

Background: [constitution](constitution.md), [architecture](architecture.md) and
[decisions/](decisions/). Most relevant: 0002 (markdown and autoescape), 0005 (template
lookup and the `builtin/` prefix), 0010 (feeds), 0011 (llms files), 0016 (the demo is
the bar), 0017 (slides).

## Problem

Markdown in deedum gives headings, lists, tables and code blocks. Anything richer, such
as a terminal window or a highlighted note, means pasting HTML into every page that
wants it. That HTML is repeated, hard to restyle later, and noisy in the markdown copies
published for language models. In a slide deck it is worse: a blank line, a `#` or a
`---` inside the pasted block is read as markdown and can break the slide.

The author should write

```markdown
<terminal title="build">
$ uv run deedum build

# a comment, not a heading
</terminal>
```

and have a template decide what it looks like. The site owns that template, as it owns
every other one.

Users: the repo owner and Claude Code sessions writing content in other repos.

## Appetite

Small: about 3 phases (parsing and rendering; built-in components and slides; demo and
docs). If something has to give, cut the self-closing form in R3.

## Terms

- **Component**: a template named `_components/<name>.html`, where `<name>` matches
  `[a-z][a-z0-9-]*`.
- **Component tag**: a tag in markdown whose name is that of an existing component.

## Requirements

Lookup

- **R1** Components follow the lookup order of decision 0005: the site's
  `templates/_components/<name>.html`, then the one deedum ships, then the shipped one
  again as `builtin/_components/<name>.html`. A site adds a component by adding a file,
  replaces a built-in by using its name, and can extend the original with
  `{% extends "builtin/_components/terminal.html" %}`. No config key, no registration.
- **R2** A tag that is not a component is treated exactly as today: raw HTML passes
  through. A page with no component tag has a byte-identical `body`, `title` and
  `description` before and after this change.

Syntax

- **R3** A component is a block. Its opening tag starts a line (indented by at most 3
  spaces) and its content runs to the first matching closing tag, which ends its line.
  Three forms work: tags on their own lines with content between them, everything on
  one line (`<callout>Short.</callout>`), and self-closing (`<name attr="x" />`), which
  has empty content.
- **R4** Everything between the tags belongs to the component. Blank lines, `# x`,
  `---`, `Note:`, code fences and other tags inside it do not end it, do not become the
  page title, and do not split a slide or start speaker notes.
- **R5** Attributes are written `key="v"`, `key='v'` or bare `key` (value `true`). HTML
  entities in values are decoded once. The same attribute twice is an error (R10).
- **R6** A component tag inside a fenced or indented code block or inline code is shown
  literally, so documentation can show the syntax.

Rendering

- **R7** A component template gets `attrs` (a mapping of the attributes), `text` (the
  raw content, common indentation and outer blank lines removed, a plain string that
  autoescape escapes) and `body` (the content rendered as markdown, safe HTML). It also
  gets `page` and the globals and filters page templates have, including those from
  `App.globals()` and `App.filters()`. Variables from `App.context(page)` are not
  available. `url()` behaves as in that page's own template, with `relative_links` too.
- **R8** Components inside `body` are rendered, so a callout can hold a terminal.
  Content used only as `text` is never interpreted: a terminal showing an unclosed
  `<callout>` builds. Jinja syntax in content or attributes (`{{ x }}`) is never
  evaluated.
- **R9** Rendered components appear wherever the page's HTML does: `page.body` in its
  own template, `body` read through `collections` by another page, the Atom feed entry,
  and the `slides` filter's `body` and `notes`. This holds for the convention build,
  for an `App` that calls `super().load_pages()`, and for the README's Python API
  example with its calls unchanged. `source`, `llms-full.txt` and the `index.md`
  siblings keep the markdown as written (decision 0011).
- **R10** Mistakes fail the build with a message, never a silent gap. A component tag
  that is never closed, or has malformed or repeated attributes, raises `ContentError`
  naming the content file, the line in that file (frontmatter counted) and the tag. A
  failure inside a component template, an undefined variable included, raises
  `RenderError` naming the component template and the page. An unclosed or malformed
  tag in a markdown file is reported before the output folder is cleared.
- **R11** The fallback description (first top-level paragraph) skips components, as it
  skips code blocks today. The fallback title ignores headings inside them.

Built-in components

- **R12** `terminal`: a window frame around a `<pre>` that shows `text` exactly, line
  breaks and `<`, `>`, `&` included. Optional `title` is shown in the window's bar;
  without it the bar has no text. Long lines scroll inside the frame.
- **R13** `callout`: a bordered box around `body`. Optional `title` is shown as a bold
  first line. Optional `type` is `note` (default), `tip` or `warning`, each with its
  own colour and a visible text label when there is no `title`, so meaning does not
  rest on colour alone. Any other `type` fails the build, naming the value and the
  three allowed ones.
- **R14** Both work without any stylesheet, script or change to the site's own
  templates: styling is inline in the component template, sized in `em`, with no fixed
  widths. They render on `page.html`, on a site's own page template and on
  `slides.html`. No network requests.

Demo and docs

- **R15** `examples/demo/` uses both built-ins, one site-defined component in its
  `templates/_components/`, and at least one component in the `talk.md` deck, without
  adding pages. `deedum check --strict` on the demo still reports nothing, and
  `deedum layout` at 375 and 1280 px reports no error on the pages that use components.
- **R16** The README and `deedum guide` (`use` and `tune`) document the syntax, the
  template variables, the two built-ins with their attributes, and how to add or
  replace a component. `docs/architecture.md` is updated, and a new file in
  `docs/decisions/` records the choices made here.

## Rabbit holes

- **Parsing.** Use a markdown-it block rule that runs before the raw HTML rule, not a
  regex pass over the source or the finished HTML. R4, R6 and slide splitting then
  follow from the token stream, and pages and slides share one parser setup.
- **When to render.** `load_pages` runs before the Jinja environment exists, `Page` is
  frozen, and `App` filters are added after the `Builder` is made. Settle this first:
  find the components while loading, render them once the environment is complete, and
  keep one code path for pages and slides.
- **Optional attributes.** Undefined names fail the build, so the built-ins must read
  optional attributes with a default. The docs show the same pattern.
- **Same-name nesting.** Not supported: the first closing tag ends the component. Say so
  in the docs instead of counting depth.
- **Slide CSS.** `slides.html` styles `.slide pre`, `.slide p` and centres the first
  slide. Check the built-ins on a first slide and on a later one.

## No-gos

- No syntax highlighting and no math, neither at build time nor in the browser. No new
  runtime dependency.
- No other built-in components: no image grid, tabs, columns or cards. A site can write
  its own.
- No inline components inside a sentence; such tags stay raw HTML as today.
- No components in templates, frontmatter, data files or the HTML `body` passed to
  `App.page()`; markdown only.
- No Python component classes, plugin system, entry points or new `App` hook.
- No JavaScript and no shared component stylesheet or asset pipeline.
- No warning for unknown tags: a custom element with its own script is legitimate.
- No changes to other repositories and no PyPI release.

## Acceptance

- `uv run poe check` passes.
- Tests cover each of R1 to R14, including a deck whose terminal holds `---`, `# x` and
  `Note:` and still gives the expected number of slides, titles and notes.
- `uv run deedum build --config examples/demo/deedum.toml --check` succeeds, and the
  built pages, the deck and the blog feed hold no unrendered component tag outside code
  examples.
