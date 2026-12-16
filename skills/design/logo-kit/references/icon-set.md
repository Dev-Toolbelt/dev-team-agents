# Icon Kit

Loaded by `.dev-team-agents/skills/design/logo-kit/SKILL.md` before building `icones/`. The kit holds images plus two integration files (`site.webmanifest`, `trecho-head.html`); no written guide. Which icon to use where is written into `brand-guide` (`/devteam:brand`) or `design-system-full` (`/devteam:design-system`), never into the capped `design-system` (`.dev-team-agents/skills/design/brand-design-system/SKILL.md` § Inputs).

File names are fixed identifiers, Portuguese words, never translated. `cor` is the brand's main color (the color table's main base color).

## Source and Fills

| Rule | Detail |
|---|---|
| Source geometry | The independent symbol when one exists, otherwise the whole master. Never a new monogram, initial or cropped word. Record which source was used |
| Derivation | Every file derives from the master's vectors; every PNG is rendered from its SVG, sRGB embedded when the tool allows |
| Fills | Main color, white `#FFFFFF`, black `#000000` only. No gradients, no shadows. Counters show the background |
| Small sizes | No stroke thickening, no removed counters. A mark unreadable at 16 px stays as it is and the report says so |
| Backgrounds | The app and badge SVGs carry an explicit vector background shape (the exception to the transparent default of `SKILL.md` § SVG Requirements); symbol and `favicon-cor`/`favicon-branco` files stay transparent |

## Mark Size

Percentage of canvas height, verified on the files.

| Family | Mark |
|---|---|
| `favicon` families | 87.5% |
| App icons and regular web icons | 72% |
| Maskable | 64%, the whole mark inside the central circle of 80% diameter (the safe zone) |

## `icones/vetores/` — 10 SVG

| File | Content |
|---|---|
| `simbolo-cor.svg`, `simbolo-branco.svg`, `simbolo-preto.svg` | The mark alone, transparent |
| `app-claro.svg` | Main-color mark on a white square |
| `app-escuro.svg` | White mark on a main-color square |
| `app-maskable.svg` | White mark on a full-bleed main-color background, larger margin (64%) |
| `badge-circular-claro.svg`, `badge-circular-escuro.svg` | Mark in a circle, light / dark variant |
| `badge-arredondado-claro.svg`, `badge-arredondado-escuro.svg` | Mark in a rounded square, light / dark variant |

Badges have real alpha outside the shape. `claro` = main-color mark on white; `escuro` = white mark on main color.

## `icones/png/` — 45 PNG

Each of the 9 non-maskable families (`simbolo-*`, `app-*`, `badge-*`) as `<family>-{64,128,256,512,1024}.png`. App PNGs are opaque and square, never pre-rounded. Symbol and badge PNGs keep alpha.

## `icones/favicon/` — 27 files

| Family | Look |
|---|---|
| `favicon` | White mark on an opaque main-color square |
| `favicon-cor` | Main-color mark, transparent |
| `favicon-branco` | White mark, transparent |

Each family: `<family>.svg`, `<family>.ico`, and `<family>-{16,24,32,48,64,128,256}.png`.

| Rule | Detail |
|---|---|
| ICO | Holds the 7 sizes, each rendered individually from the SVG, never one 256 px image renamed |
| No ICO tool | Omit the ICOs and report the step as missing. Never install a tool, never rename a PNG to `.ico` |

## `icones/web/` — 7 files

| File | Rule |
|---|---|
| `apple-touch-icon.png` | 180 px, opaque, full square (the system rounds it) |
| `icon-192.png`, `icon-512.png` | Opaque, purpose `any`, 72% mark |
| `icon-maskable-192.png`, `icon-maskable-512.png` | Opaque, full-bleed main-color background, maskable proportions |
| `site.webmanifest` | JSON, see below |
| `trecho-head.html` | Head snippet, see below |

### `site.webmanifest`

All five keys are required and no others are allowed (no `start_url`, `scope`, `display`: those belong to the project; the CLI refuses anything else). Names carry no invisible or bidi characters.

| Key | Value |
|---|---|
| `name`, `short_name` | The brand name, at most 60 characters, no `<` or `>` |
| `theme_color`, `background_color` | The main color as `#RRGGBB` |
| `icons` | The four web icons; each with all four keys `{"src", "sizes", "type", "purpose"}` with `src` a bare file name relative to the manifest, `sizes` `"192x192"` or `"512x512"`, `type` `"image/png"`, `purpose` `"any"` or `"maskable"` |

### `trecho-head.html`

One tag per line, nothing else: no comment, no blank line, no indentation, ASCII only, at most 10 lines and 2 KB. Paths assume `icones/` is published at the site root. The `theme-color` content is the main color `#RRGGBB`.

```
<link rel="icon" href="/icones/favicon/favicon.ico" sizes="16x16 24x24 32x32 48x48 64x64 128x128 256x256">
<link rel="icon" href="/icones/favicon/favicon.svg" type="image/svg+xml" sizes="any">
<link rel="icon" href="/icones/favicon/favicon-32.png" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="/icones/web/apple-touch-icon.png" sizes="180x180">
<link rel="manifest" href="/icones/web/site.webmanifest">
<meta name="theme-color" content="#RRGGBB">
```

| Rule | Detail |
|---|---|
| Attribute order | `rel`, `href`, `type` (when present), `sizes` (when present) |
| `href` | Starts with `/icones/`, characters `[a-z0-9/._-]` only, no `..` |
| `type` | Only `image/svg+xml`, `image/png` or `image/x-icon`, and it agrees with the file extension |
| `rel` and extension | `manifest` → `.webmanifest`; `apple-touch-icon` → `.png`; `icon` → `.ico`, `.svg` or `.png` |
| Real images | Every PNG and ICO has a valid file signature (the commit checks it) |
| No ICO written | Drop the `.ico` line and report it |

The workflow commit leaves out a file that breaks these rules.

## `icones/prancha-icones.png`

Icon board, 3600 × 2400 px, sRGB. Shows the 9 families, the favicon examples at their real sizes, and the maskable inside a circular crop. Preview backgrounds appear on the board only and are never baked into a transparent file. Compose it from SVG or HTML rendered to PNG, text never drawn by an image generator, text in the `language` of `preferences.json`.

## Verification

- [ ] File count: 10 vectors, 45 PNGs, 27 favicon files (21 PNGs, 3 SVGs, 3 ICOs), 7 web files, 1 board
- [ ] Every PNG has exactly its named dimensions; app, web and maskable PNGs are opaque, the others keep alpha
- [ ] Each ICO holds the 7 sizes (check the frames), or its absence is reported
- [ ] Maskable: the whole mark sits inside the central circle of 80% diameter, measured on the file
- [ ] Mark sizes match the table above on the files
- [ ] `site.webmanifest` parses as JSON with exactly the keys above; each `src` exists beside it
- [ ] `trecho-head.html` matches the snippet format; every `href` points at a file in the kit
- [ ] No gradient, shadow or color outside main, white and black
