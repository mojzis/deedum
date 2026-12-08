---
template: slides.html
description: A short slide deck built from one markdown file.
---

# Slides from markdown

A deedum demo deck

Note: This line is a speaker note. Press `n` to show it.

---

## How it works

- `template: slides.html` in the frontmatter
- a `---` line starts a new slide
- a paragraph starting with `Note:` begins the speaker notes

---

## Keys

| key | does |
| --- | --- |
| → space PageDown | next slide |
| ← PageUp | previous slide |
| `n` | speaker notes |
| `f` | full screen |

Print the page to get one slide per PDF page.

---

## Code works too

```python
import deedum

deedum.load_site(".")
```

Back to the [home page](/demo/).
