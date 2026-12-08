# 0017 Slide decks as a built-in page template

Date: 2026-12-08
Status: accepted

## Context

The user wants deedum to make presentations too, so a talk can live on the same site
as everything else. The constitution rules out plugins, asset pipelines and network
access at build time. Custom tags in markdown (calmcards-style `<terminal>` and the
like) were considered at the same time and left for later.

## Decision

- A deck is a normal page with `template: slides.html`. It keeps every head tag,
  the sitemap entry and its `index.md`.
- `split_slides` (content) parses the page's markdown source and cuts it at
  top-level `hr` tokens, so a `---` inside a blockquote or a setext heading never
  splits. The first `# heading` stays on slide one (it is the title slide). A
  top-level paragraph starting `Note:` and everything after it on that slide become
  the notes. Empty slides are dropped.
- The `slides` filter (`page | slides`) exposes it to any template.
- `slides.html` is one self-contained page: inline CSS and a small inline script
  (keys, click and swipe, `#n` hash, `n` for notes, `f` for full screen). 16:9 slides
  sized with container query units; print CSS gives one slide per page. No reveal.js
  or other dependency, nothing fetched. Without JavaScript the slides stack.
- Theming is template overriding as elsewhere (decision 0005): extend
  `builtin/slides.html` and add CSS in the `style` block. CSS variables (`--accent`,
  `--font`, `--paper`, ...) are the knobs. Shipped themes are left for later.

## Consequences

- A `---` directly under a paragraph line is a setext heading, not a slide break:
  the docs say to put a blank line before it.
- The demo gains a deck at `/talk/`, so the demo page count goes from 13 to 14.
