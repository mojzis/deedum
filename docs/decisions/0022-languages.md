# 0022 Sites in more than one language

Date: 2026-12-24
Status: accepted

## Context

Pages could carry `lang` and `alternates` by hand, and `docs/pitch.md` listed "No i18n
machinery" as a no-go. A site with a second language showed that by hand does not hold
up: every page repeats the addresses of its translations, `content/cs/` becomes a
collection called `cs`, and every `url('team/')` in a shared template leads back to the
default language. **This decision replaces that no-go.** deedum still translates nothing.

## Decision

- **Opt-in.** `languages = ["en", "cs"]`; `lang` is the default one and must be listed.
  Without the key a site builds byte for byte as before.
- **Same path, same page.** `content/cs/team/ann.md` translates `content/team/ann.md`.
  The default language stays at the root. Pairing uses file paths, never addresses, so a
  translated `slug` cannot break it. Pages without a file (made by an `App`) pair by
  address below the language folder, or by `alternates` that name a page of the site.
- **hreflang** sets include the page itself and `x-default` (the default language's
  page; none when it is missing). They are reciprocal: a noindex page is in no set, and a
  page with its own `alternates` is claimed only by the pages it names. A page without a
  translation has no set. Filled in `load_pages`, and again in the build after the app
  added its pages, so head and sitemap read one value.
- **A folder's `slug`** comes from the folder's page, `team.md` or `team/index.md`, and
  only in language folders: default addresses must not move. `index.md` may carry a slug
  there because a site that uses `team/index.md` would otherwise have no way to
  translate the folder name. A language's own `index.md` may not. A draft's slug counts,
  so publishing it moves nothing.
- **`url()` takes the default language's address** and follows the page being rendered,
  falling back to the default language. An address of another language's page is left
  alone unless `lang=` is given, so `url(p.url)` works for any page `p`. The page's
  language is its `lang` when that is configured, else its folder's.
- **`translation(lang)`** is a finished link to the current page in that language, or
  none. A separate function, because the address passed through `url()` would be mapped
  back. Noindex translations count: a reader may switch to them. It is a template
  function and not a page field so that a frontmatter key of that name keeps working on
  sites without `languages`.
- **`collections` follows the page's language**, like `url()`: the same template lists
  the right pages. A name with no page in the language is an empty list, because an
  undefined one would fail the build. No fallback to untranslated pages: that would mix
  languages in one list.
- **Feeds and the llms lists cover the default language**; `index.md` siblings are written
  for every page. The head links feeds only from default-language pages.
- A language's home counts as a home: its `<title>` is the site title alone.
- **`deedum links`** starts at every language's home and follows no link between
  languages. The language switch reaches every translation, so counting it would hide
  pages a reader of one language cannot find.

## Consequences

- Templates serve every language unchanged as long as they link through `url()`.
  `absolute()`, `Site.url()` in Python and links in markdown do not follow the language.
- The Python API needs `Builder(..., pages=pages)` for `url()` to know translations.
- Frontmatter is not inherited: a translation repeats `template`, `image` and `date`.
- Not here yet: translated strings in templates, and check warnings for missing
  translations. Both can build on `Translations`.
- `translation` is a reserved global name for an `App` on a site with `languages`.
