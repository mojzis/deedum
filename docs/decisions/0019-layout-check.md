# 0019 `deedum layout`: screenshots and layout findings from a real browser

Date: 2026-12-14
Status: accepted

## Context

On Kelly's site (a deedum site) text flowed out of its bordered box and nobody
noticed. `deedum check` reads HTML and cannot see layout. The user wants deedum to
help Claude notice such things: screenshots at a chosen width, smallest first, and
detection, since the browser knows when something is off
(ideas: `projects/deedum/ideas/layout-check.md`). The user also asked for guidance
on when to run it: not all the time, but sometimes.

## Decision

- A separate command, `deedum layout [DIR]`, not a flag on `check`: it is slow
  (a browser per width and page) and needs a browser, `check` is neither.
- One command for screenshots and detection. It always writes a full-page screenshot
  per page and width, and a cropped screenshot per finding with the element outlined
  (at most 10 crops per page and width).
- Playwright's Chromium, as the optional extra `deedum[layout]`. A plain install stays
  light; without the extra or the browser, the command fails with a hint naming the
  install command. Playwright is in the dev group so the tests run; CI installs
  Chromium.
- It runs on a built folder only, served read-only on `127.0.0.1` through `serve`'s
  resolver (base path and `404.html` as in `serve`). No build, no live mode in
  `serve`.
- Widths: `--width`/`-w`, repeatable, default 375 px (a phone). Viewport height 800.
- Small first, detail on demand. The user meant resolution as file size too: page
  screenshots are scaled down (Pillow, already a dependency) to `--shot-width`,
  400 px by default, and the report says which widths were scaled. Finding crops
  stay at full size. `deedum shot PAGE` takes one full-size screenshot of a page,
  an element (`--selector`, as printed in a finding) or a region (`--clip X,Y,W,H`
  in page px), with `--scale` for pixel density. It writes to `zoom/` in the same
  screenshot folder, numbered, never overwriting; the next `layout` run clears it.
- Findings, from a script run in the page (`deedum/layout.js`):
  - **error** `overflow`: content bigger than its box while `overflow` is visible;
    only the innermost such element. A vertical spill under half the font size is
    glyphs in a tight line-height and is not reported.
  - **error** `page-scroll`: the page is wider than the viewport; names the
    outermost elements reaching past the right edge.
  - **error** `broken-image`; **error** `script-error`; **error** `request-failed`
    for the site's own origin, **warning** for other origins.
  - **warning** `overlap`: line boxes of two text nodes intersecting (text clipped
    by an `overflow` ancestor, or hidden, does not count). A heuristic, so a warning.
  - **warning** `console-error`, except Chrome's own "Failed to load resource" lines,
    which the network findings cover.
- `data-deedum-ignore` on an element skips it and its children. Overflow that an
  element clips or scrolls (`overflow` other than visible) is never reported.
- Exit 1 on errors, `--strict` on warnings too, like `check`.
- Screenshots go to a temp folder per site folder, or `--shots DIR`. The folder is
  cleared each run, so deedum refuses a non-empty folder it did not make (it marks
  its own with `.deedum-layout`).
- The same finding (width, kind, selector, detail) on several pages is printed once
  with a count: a shared template repeats its bug on every page.
- When to run it, written into `deedum guide use`: after changing templates or CSS,
  after adding a new kind of page or wide content, and before a deploy that changes
  the look. Not after every content edit, not in a commit hook.

## Consequences

- Pages load whatever they link to, external fonts and scripts included, so the
  result matches what visitors see but needs the network for those.
- The detection is Chromium-only (`checkVisibility`); other engines are not checked.
- Tried on the demo and four real sites: it found the overflowing email in Kelly's
  footer at 1280 px and long source URLs that make ottowww's teacher pages scroll
  sideways on a phone; no false positives after the line-height and `<details>`
  fixes.
