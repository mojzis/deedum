# 0020 `deedum links`: the link graph of a built site

Date: 2026-12-16
Status: accepted

## Context

Kelly's site grew page by page in a hurry, and the user suspected its pages were
not linked to each other in a sensible way. `deedum check` finds broken links but
says nothing about how pages connect. A first count showed why a plain count is
useless: the nav and footer link every page to every top page, so everything
looks connected. The real gaps showed only in the links written into the pages:
`/contact/` linked nowhere, the horse pages linked only back up, and `/support/`
had few links in.

## Decision

- A separate command, `deedum links [DIR]`, read-only on a built folder like
  `check`. Not part of `check`: its findings are advice about the structure of a
  site, not breakage, and a link `check` already passes is fine here too.
- Two kinds of link. **nav**: an `<a>`/`<area>` inside `<nav>` or
  `role="navigation"`, or inside a `<header>`/`<footer>` that is not within `<main>`
  or `<article>`. **body**: every other one. Links to files (PDFs, images), outside
  the site, broken or to the page itself are not edges. `404.html` is left out.
- Depth is clicks from home over any link, nav included: what a visitor can do.
- Warnings, never errors (exit 0; `--strict` exits 1 on any):
  - `orphan`: no page links here;
  - `unreachable`: linked from somewhere, but not reachable from home;
  - `deep`: more than `--max-depth` (3) clicks from home;
  - `dead end`: the page body links to no other page.
  Noindex pages and home are never flagged: a hidden page is hidden on purpose.
- Output: a table, fewest body links in first (where linking is thin), then the
  warnings and a summary. `--json` prints the whole graph for an agent. `--html FILE`
  writes a standalone page that draws the graph (no CDN, no build), body links by
  default and nav links on a toggle, with each page's links in and out on click.
- No per-page ignore marker yet: noindex covers the case met so far (a page waiting
  for content).

## Consequences

- Every deedum site gets the check for free; so does any folder of built HTML.
- "Thin" (few body links into an important page) is shown, not judged: deedum does
  not know which pages matter.
- The nav/body split relies on semantic HTML. A site whose menu is a bare `<div>`
  reports its menu links as body links.
