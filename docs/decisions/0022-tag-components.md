# 0022 Tag components in markdown

Date: 2026-12-24
Status: accepted

## Context

Anything richer than plain markdown (a terminal window, a highlighted note) meant
pasting HTML into every page. Decision 0017 left custom tags for later. See the
[pitch](../pitch.md). This covers pages, slide decks and the two components deedum
ships, `terminal` and `callout`.

## Decision

**Lookup.** `<note ...>` is a component when the template `_components/note.html` exists
in the lookup order of decision 0005. No config, no registration, no hook. Any other tag
is raw HTML as before, without a warning.

**Syntax.** One markdown-it block rule, ahead of all others, emits one token.

- The name matches `[a-z][a-z0-9-]*`. The tag starts a line, indented by at most 3
  spaces, and may directly follow a paragraph line. Tags in code stay literal.
- The whole opening tag is on one line. `<name />` has empty content.
- The first `</name>` ends the component, so a component cannot hold itself. In a list
  item or quote it must close inside that item or quote.
- Both `</name>` and `<name />` must end their line: text after them is a
  `ContentError`.
- Attributes are `key="v"`, `key='v'` or bare `key` (true), separated by whitespace.
  Entities are decoded once and only with their `;`, so `?a=1&copy=2` survives.
- Inside a raw HTML block (`<div>` with no blank line after it, a comment) markdown is
  not parsed, so component tags there stay raw too.

**Template variables.** `attrs`, `text` (dedented plain string, autoescaped), `body` (the
content as markdown) and `page` (the page holding the tag), plus the environment's
globals and filters. `App.context()` variables are not there. Read optional attributes
with a default, `attrs.title|default("")`.

`attrs` has keys and no methods: `attrs.items` and `attrs["items"]` are the attribute
`items`, or undefined when the tag has none, never the dict method. So `attrs.get(...)`
and `attrs.items()` are a `RenderError`; use `|default` and the `items` filter
(`attrs|items`). `"x" in attrs` and `attrs|xmlattr` work.

**Link definitions.** Those of the page (`[a]: /x`) work in the `body` of its components.
Those inside a component stay in it. When both define the same label, the page's one
wins, wherever it stands in the file.

**`body` is detected statically.** While loading, the template and those it extends,
includes or imports by constant name are searched for the name `body`.

- Found, or a template name is computed: the content is parsed as markdown at load, so
  mistakes nested in it are reported then.
- Not found: the content is never read as markdown, and a terminal can show an unclosed
  tag. `body` is then not passed at all.
- A mention in a branch never taken counts. We accept that. An override that shows only
  `text` but extends a template using `body` still gets its content checked.
- This parses component templates with plain Jinja: tags from a Jinja extension added to
  `builder.env` by a build script are a syntax error in them.

**Rendering happens on reading.** `load_pages` runs before the environment is complete,
so a page with components carries an `UnrenderedBody`; other pages keep plain `Markup`.
Reading `page.body` while an environment is active returns the HTML, rendered once per
page and environment. `render_page`, `Builder.finish` and the convention build (from the
first `context()` to `after_build()`) make theirs active through a context variable.
Nothing is stored on the page, so two builders can share pages.

**An unrendered body is not text.** Outside a build, `str`, `len`, `in`, string methods
and the like raise a `DeedumError`, never give an empty or raw string. Passing it along
(`dataclasses.replace`) works. It is true, and left out of the page's hash.

**Errors.** Mistakes in markdown raise `ContentError` as `<file>:<line>: <tag> ...`, with
the line in the file, before the output is cleared. Any failure in a component template,
a cycle through `page.body` included, raises `RenderError` naming that template and the
page. Syntax errors in a used component template surface at load. A missing attribute is
reported as `the tag has no attribute 'x'`.

**Slides.** The `slides` filter parses `page.source` with the same rule and renders
through the same path as `page.body`, so `split_slides` sees a component as one token:
`---`, `# x` and `Note:` inside it do nothing. Components work in slide bodies and in
notes; link definitions are shared by the whole deck.

- The deck is parsed again on each use of the filter. Mistakes in a markdown file are
  already reported at load, with file and line.
- A deck from `App.page(source=...)`, or with a replaced `source`, has no file to point
  at: the message says `source of page 'd/':3: ...`, counting lines of the source. It is
  a `RenderError` raised while rendering, so the output has been cleared by then.
  Only mistakes in markdown files are reported before clearing.
- A component that reads `page|slides` of the deck holding it is refused with the same
  guard as one that reads its own `page.body`.

**`fail(message)`** is a global in every template: it stops the build with `message`, as
a `RenderError` naming the template and the page. Jinja has no such thing, and a
component must be able to refuse a wrong attribute. The message is plain text, never
rendered. `App.globals()` may not define `fail`.

**Built-in components.** Both are styled by inline `style` attributes only, in `em`, with
no stylesheet, script or request, so they work on any template. The root is a `<div>`
with class `deedum-terminal` or `deedum-callout`, for a site's CSS. Each has one block,
`title`, for an override that extends `builtin/_components/<name>.html`. A bare `title`
fails; an empty one counts as none. For `callout` a title of only whitespace counts as
none too, so its first line is never blank. Unknown attributes are ignored, as in HTML.

- `terminal`: `title` (optional, shown in the bar). Shows `text` exactly in a dark
  window; long lines scroll inside it. It never reads its content as markdown.
- `callout`: `type` (`note` by default, `tip` or `warning`, matched exactly) and `title`.
  Without a title the bold first line is `Note`, `Tip` or `Warning`, so the meaning does
  not rest on colour. Any other `type` fails. The check is in the template, not in
  Python, so a site that replaces `callout` can have its own types and language.

**Demo and docs.**

- The demo's own component is `card`: a box styled by a class in the site's stylesheet,
  in contrast to the inline-styled built-ins, with a title that links through `url()`.
  Like the built-ins it refuses an attribute without a value. deedum itself ships no card.
- An unknown tag gives no warning, so a component template that goes missing leaves a raw
  tag nobody reports. A test therefore searches the built demo pages and the feed's
  content for the tag of every component file, the demo's and the built-in ones. It skips
  `index.md` and `llms-full.txt`, which keep the tags.
- The README's component example is built by a test, as its Python example is
  (decision 0016), so it cannot drift from the code.

## Consequences

- `App.load_pages` overrides that search or change `page.body` as a string fail on pages
  with components; they can use `page.source`, or read the body in `context()`.
- `source`, `llms-full.txt` and `index.md` keep the tags as written (decision 0011).
- Adding a component template named like an HTML tag in use (`div`) changes those tags.
- Shipping `terminal` and `callout` turns raw `<terminal>` and `<callout>` tags in
  existing sites into components.
- A component too tall for its slide is cut by the slide, like any other content.
- A page read by many others is still rendered once per build.
