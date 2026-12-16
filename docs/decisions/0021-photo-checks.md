# 0021 Photo checks in `layout`, and `shot --image`

Date: 2026-12-16
Status: accepted

## Context

On Kelly's site the owner kept finding photos that looked wrong on her laptop: a hero
cropped to a band that showed only a horse's teeth, a hero cutting off faces, a
small photo blown up and speckled. `deedum layout` (decision 0019) saw nothing: the
images loaded and nothing overflowed. Reviewing a new photo meant finding every page
that shows it and screenshotting it at a phone and a desktop width by hand; the site
grew its own script for that (`scripts/check-photos.py` in kelly).

## Decision

- Two more `layout.js` findings, both **warnings** (a crop or a soft photo can be
  fine; a person has to look):
  - `upscaled-image`: a photo shown more than 1.25x bigger than its file, in CSS px.
    For `<img>` by its `object-fit`; for a CSS background only `cover` and `contain`
    (other sizes are patterns). The natural size of a background is read by loading
    it in the page, so the script is now `async`.
  - `cropped-image`: an `object-fit: cover` image or `background-size: cover`
    background whose box shows under half the photo's area.
  - Not photos: boxes under 48 px either way, SVGs, `data-deedum-ignore`.
- `deedum shot --image NAME`: instead of a page, screenshot every element that shows
  NAME (`<img>` source or computed background) on every page whose HTML names it, at
  each `-w`. `-w` is now repeatable for `shot PAGE` too. Shots go to `zoom/` like
  other `shot` output.
- The guide asks for it after putting a photo on a page: phone and desktop, subject
  in frame, sharp.

## Consequences

- On Kelly's site at 375 and 1440 px it reported 9 warnings: the 579 px About photo
  (2.5x enlarged on desktop) and heavy crops of heroes, among them the Contact hero
  on desktop (38 %) and the drawings hero on a phone (37 %). The teeth crop it was
  built for (1600x1368 in a 1440x420 band) shows 34 % and would have been flagged.
- Pages are found by their HTML naming the image, so `shot --image` misses an image
  set only in a stylesheet.
- Upscaling is measured in CSS px; a 2x screen needs twice the pixels to look sharp
  and is not checked.
- Kelly's `scripts/check-photos.py` can go once it uses this version.
