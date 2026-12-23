# Astro Target

What an approved prototype (`.dev-team-agents/skills/design/site-prototype/SKILL.md`) is ported to. The shape below was extracted from three production static sites; the "Foundation gaps to close" list is what all three still missed, and the foundation sprint closes it. This file is the only home of stack-specific detail for the static-site flow: agent bodies and commands point here and never restate it.

## Target Structure

```
<site>/
  astro.config.mjs            # output: "static", @astrojs/sitemap, Tailwind integration (applyBaseStyles: false)
  tailwind.config.mjs         # theme.extend maps to var(--…) only — a token map, never a second palette
  biome.json                  # lint + format; restricted imports (NuviCMS section)
  tsconfig.json               # strict, alias "@/*" → "src/*"
  vitest.config.ts            # unit tests + Astro Container API render tests
  .nvmrc                      # the one Node version (see gaps)
  .env.example                # every env key the build reads, no values
  public/
    images/                   # images served as they are (logos with aspect-ratio var)
    icones/                   # the kit's icones/favicon/ and icones/web/, copied as they are
    robots.txt                # generated, not hand-written (see SEO)
  src/
    layouts/BaseLayout.astro  # the only layout: <head>, SEO, fonts preload, header, footer, system slots
    components/
      layout/                 # Header, Footer, MobileMenu
      sections/               # one section per .astro, scoped <style>
      system/                 # CookieBanner, ContactFAB, Signature, NotFound and legal blocks
      ui/                     # Button, Icon, Container … shared primitives
      SEO.astro               # og, twitter, canonical
    pages/                    # file names in the site's language (they are the URLs); code in English
      index.astro
      404.astro
      <legal pages>.astro     # privacy, cookies, terms
    styles/
      global.css              # imports tokens.css and fonts.css, base element styles
      tokens.css              # :root custom properties
      fonts.css               # @fontsource imports
    config/
      site.ts                 # name, URL, contact, social, locale
      navigation.ts           # header and footer links
      ui-labels.ts            # every interface label
      content/*.ts            # per-page section content when not from a CMS
    utils/*.ts                # typed logic imported by plain <script> tags; JSON-LD builders
    assets/                   # content images processed by astro:assets
    generated/nuvicms/        # content snapshot (NuviCMS section only)
  tests/                      # Vitest unit and render tests
```

**Config-first.** No human-readable literal lives in an `.astro` file: copy comes from `src/config/` or the CMS, so a `.astro` file holds structure and style only.

## Mapping — Prototype → Astro

| Prototype | Astro |
|---|---|
| `shared/tokens.css` | `src/styles/tokens.css`, same names; Tailwind `theme.extend` points at the vars |
| `shared/fonts.css` (Google Fonts `@import`) | `src/styles/fonts.css` with the packages named in its comment (§ Fonts) |
| `shared/base.css` | `src/styles/global.css` |
| `shared/viewer.css`, `index.html` viewer | Not ported |
| `sections/<section_id>.css` (or `direction-<id>/sections/`) | Scoped `<style>` in `src/components/sections/<Component>.astro`, `Component` from the content map |
| `<section data-section="…">` | One `<Component />` call in the page, in the same order |
| `data-field="<field id>"` | A typed key in `src/config/content/<page>.ts` or a CMS field, by the content map's source column; `content.json` seeds the config files |
| `data-system="header" / "footer" / "mobile-menu"` | `src/components/layout/*` |
| `data-system="cookie-banner" / "contact-fab" / "signature"` | `src/components/system/*`, rendered once by `BaseLayout.astro`; `signature` is `AstrotechSignature.astro` |
| `data-system="404" / "legal-<slug>"` | `src/pages/404.astro` and the legal pages, with the site's standard legal templates |
| `shared/scripts/<behavior>.js` | A plain `<script>` in the owning component importing typed logic from `src/utils/<behavior>.ts` |
| `assets/` SVG logos and icons; raster logos the pages link in the logo kit folder | `public/images/` (logo as `<img>` with an aspect-ratio var) |
| The pages' favicon links to `icones/` in the logo kit folder | Copy `icones/favicon/` and `icones/web/` to `public/icones/favicon/` and `public/icones/web/`, keeping the subfolders, and paste `icones/web/trecho-head.html` as is into `BaseLayout.astro`'s `<head>` (its paths already point at `/icones/`); a kit with only `favicon/` has no snippet: write the tags by hand |
| `assets/client/` photos | `src/assets/` through `astro:assets` `<Image>` (width, height, formats, lazy) |
| Page `<title>` / meta description | `SEO.astro` props from `src/config/` or the CMS |

## Conventions

| Area | Rule |
|---|---|
| Build | Astro static (`output: "static"`); TypeScript strict; alias `@/*` |
| Styling | Tailwind only as a token map (`applyBaseStyles: false`); component styles scoped; no hardcoded color in `src/components` or `src/layouts` |
| Lint and format | Biome |
| Tests | Vitest; Astro Container API render tests for sections and system components |
| Images | `astro:assets` `<Image>` for content images; `<img>` for logos |
| Fonts | § Fonts |
| SEO | `SEO.astro` (og, twitter, canonical), JSON-LD from `src/utils/`, `@astrojs/sitemap`, generated `robots.txt`, OG image 1200×630 with a content hash in its name |
| System | Branded 404, three legal pages (privacy, cookies, terms), LGPD cookie banner, WhatsApp contact button, and the required credit line as the `AstrotechSignature` component (content map `system-signature`) |

## Fonts

| Point | Rule |
|---|---|
| Packages | Self-hosted through `@fontsource/<family-slug>`, one package per family; no CDN fonts |
| Check while prototyping | `npm view @fontsource/<family-slug> name` when npm is available. A family without a package is not used; an unverified one is listed as an assumption in the record doc |
| Prototype comment | The comment above the Google Fonts `@import` in `shared/fonts.css` names the `@fontsource/*` packages that replace it |
| Port | `src/styles/fonts.css` imports those packages; two woff2 files preloaded in `BaseLayout.astro` |

## Dev

- Node from `.nvmrc`; `npm ci`; `npm run dev` runs `astro dev`.
- `predev` / `prebuild` scripts run any snapshot fetch (NuviCMS section) before Astro starts.
- `.env.example` lists every key; the real `.env` is git-ignored.
- The README states the dev port, the commands and the deploy path as they are, not as they were planned.

## CI

| Job | Steps |
|---|---|
| Build | `npm ci`, tests, `astro check`, `astro build` |
| Checks (parallel) | Asset sizes; hashed video file names; leftover placeholders; hardcoded colors in components and layouts; internal links; OG image hash |
| Lighthouse CI | Against the built `dist/` |
| Links | lychee over the built site |

## Production

- `nginx:alpine` serving `dist/`, behind nginx-proxy and Cloudflare.
- HTML: `Cache-Control: no-cache, must-revalidate`; hashed assets: `public, max-age=31536000, immutable`.
- `try_files $uri $uri/ $uri.html =404` with the branded `404.html`.

## NuviCMS

Only when the run's `cms` option is `nuvicms`. With `cms=none` content lives in `src/config/` and content collections, and none of this section applies.

| Point | Rule |
|---|---|
| SDK | `@astrotech-sh/nuvicms-api-sdk`, installed with `--save-exact`. The version is chosen at sprint time: the newest one published at least 7 days earlier (`npm view @astrotech-sh/nuvicms-api-sdk time --json`), so a release minutes old, possibly from a compromised account, is never pinned. Never copy a version from another project. After the install, `npm audit signatures` must pass and `package-lock.json` is committed. Public npm: no `.npmrc` |
| API first | Read the current OpenAPI spec before writing the adapter; the adapter's types follow it, not memory |
| Snapshot | A fetch script run from `predev` and `prebuild` writes the content snapshot into `src/generated/nuvicms/`; the build reads the snapshot, never the API at render time |
| Env | `NUVICMS_*` keys in `.env.example`, values only in the real `.env` and the CI secret store |
| Restricted import | Biome `noRestrictedImports` on `@astrotech-sh/nuvicms-api-sdk/content`, so only the adapter reaches the content client |
| Site key | CI guards fail when the site key appears in `dist/` or in tracked source |
| Node | `nuvicms.json` declares the same Node version as `engines` |
| Deploy | Through the NuviCMS deploy API |
| Fields | The content map's `source` column decides which fields come from NuviCMS and which from config or content collections |

## Foundation Gaps to Close

The foundation sprint closes every item; each is a task with its own check.

- [ ] Biome lint runs in CI, not only locally
- [ ] One Node version, pinned in `.nvmrc`, `engines`, `nuvicms.json` (when present) and CI
- [ ] The hardcoded-color check also covers misuse of `tokens.css` and every file under `src/components`
- [ ] One Lighthouse budget: performance, accessibility, best practices and SEO at 0.9 or more; exceptions documented one by one
- [ ] An axe accessibility check in CI
- [ ] Per-page visual regression against screenshots of the approved prototype (Playwright)
- [ ] A post-deploy smoke check of the live URL: a green deploy job only means the deploy was requested
- [ ] `astro:assets` actually used for content images
- [ ] No CDN fonts or icons
- [ ] Docs (README ports, deploy) match reality
