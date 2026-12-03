# Share Preview Rules

The one home of every share-preview rule: text lengths, tags, image requirements and image content, for Open Graph and Twitter Card previews. `share-preview-check.md` (the audit), `seo-guide-structure.md` (the planning guide) and the `og-image` skill take their numbers from here and carry none of their own.

Every row is **Official** (a platform or spec document says it) or **Heuristic** (a checker or practitioner rule of thumb, no platform publishes it). Severity is not decided here: SKILL.md § Quality Gate Output Format and `share-preview-check.md` § Step 3. Official facts are as last verified 2026-11-30. X's own pages are legacy pages that docs.x.com no longer hosts: its numbers were read from search excerpts of `developer.x.com` and `dev.twitter.com`, so treat them as the last published values, not as confirmed current ones.

## opengraph.xyz — what its labels mean

opengraph.xyz is a heuristic checker; its rules are the reason a reader sees these labels. Each row points to the section that owns the rule.

| Label shown | Condition | Rule lives in |
|---|---|---|
| Title is missing | `og:title` absent (it falls back to `<title>`) | § Tags |
| Title is too long | `og:title` over 60 characters | § Text Lengths |
| Description is too long | `og:description` over 125 characters | § Text Lengths |
| Description is short | `og:description` under 50 characters; the tool says aim for 80–125 | § Text Lengths |
| Description missing | no `og:description`; platforms render only the title | § Tags |
| `<title>` too long / too short / missing | over 60, under 30, absent; the tool says aim for 50–60 | § Text Lengths (points to `search-appearance.md`) |
| Meta description too long / short / missing | over 160, under 70, absent; the tool says aim for 120–160 | § Text Lengths (points to `search-appearance.md`) |
| `og:image` unquoted attributes | attribute values without quotes; WhatsApp ignores the tag | § Tags |
| Image file is heavy | over 1 MB, and a stronger message over 5 MB; the tool says recompress below 1 MB | § Image Technical |
| Image dimensions are off | ratio within 0.05 of 1.91 but not exactly 1200×630 | § Image Technical |
| Image aspect ratio is wrong | any other ratio | § Image Technical |
| Image is invalid / missing | the image fails to load, or no `og:image` | § Image Technical |
| Image is missing conversion text | an AI pass found no clear headline and/or no call to action | § Image Content |
| `twitter:card` message | `summary`, another value, or absent; the tool says use `summary_large_image` | § Tags |
| `twitter:title` / `twitter:description` message | over 70 / over 200; absent is fine when the `og:` tag exists | § Text Lengths |
| `og:site_name` missing | Discord shows it above the title; without it the card looks anonymous | § Tags |

opengraph.xyz does **not** check: `og:url`, `og:type`, `og:image:alt`, https, `og:url` against the canonical, `og:locale`, a minimum image size. The audit covers them (`share-preview-check.md`).

## Text Lengths

`<title>` and the meta description are search-snippet fields, not share fields: their numbers live in SKILL.md § On-Page SEO Checklist and `search-appearance.md`, and this skill follows them (title about 50–60, description about 140–160, both *heuristic*, truncation is by pixel width). opengraph.xyz's bands (50–60 and 120–160) differ only in the description floor; that is a heuristic difference between two checkers and no second set of numbers is adopted here.

| Rule | Threshold | Source | Type |
|---|---|---|---|
| `og:title`, adopted | at most 60 characters, hard cap 70 | OGXYZ, UXP | Heuristic |
| `og:title`, content | no site name or branding in it; `og:site_name` carries it | FB-WM, APL | Official |
| `og:title`, Discord | 70 bytes, 3 lines | DC | Official |
| `og:title`, WhatsApp | shown bold, at most 2 lines | WA | Official |
| `og:title`, LinkedIn | truncates near 70 (one source) | single source | Heuristic |
| `og:description`, adopted | 80–125 characters; under 50 is too short | OGXYZ | Heuristic |
| `og:description`, spec | one to two sentences | OGP | Official |
| `og:description`, Facebook | usually 2 to 4 sentences | FB-WM | Official |
| `og:description`, WhatsApp | 1–2 lines; 80 characters suffice | WA | Official |
| `og:description`, Discord | 350 bytes, 20 lines, plain text | DC | Official |
| `twitter:title` | at most 70 | X | Official (legacy) |
| `twitter:description` | at most 200 | X | Official (legacy) |
| `twitter:image:alt` | at most 420 | X | Official (legacy) |
| `og:image:alt`, Discord | 4096 characters; over it, no preview | DC | Official |
| `og:site_name`, Discord | 256 characters; over it, no preview | DC | Official |
| Any URL, Discord | 2048 characters; over it, no preview | DC | Official |
| Other checkers | smler 30–60 / 120–160; UX Pilot flags over 70 / over 200 | SMLER, UXP | Heuristic |

The meta description's band does not apply to `og:description`: a share card shows about 125.

## Tags

| Rule | Requirement | Source | Type |
|---|---|---|---|
| Spec-required | `og:title`, `og:type`, `og:image`, `og:url` | OGP | Official |
| `og:image:alt` | set with `og:image`; describes the image, not a caption | OGP | Official |
| Several `og:image` | repeat the tag; the first wins; `:width` and the like attach to the preceding `og:image`; Discord shows a gallery of at most 4 | OGP, DC | Official |
| `og:locale` | `language_TERRITORY` (default `en_US`); alternates in `og:locale:alternate` | OGP, FB-WM | Official |
| `og:site_name` | always set (Discord shows it above the title) | OGXYZ, DC | Heuristic |
| Facebook basic set | `og:url`, `og:title`, `og:description`, `og:image`; `og:type` defaults to `website`; `og:locale` | FB-WM | Official |
| `fb:app_id` | only for Facebook Insights | FB-WM | Official |
| `og:url` | the canonical URL, undecorated (no session, user or counter parameters) | FB-WM, WA | Official |
| `og:url` equals the canonical | flagged when different | SC, OGIO | Heuristic |
| LinkedIn required | `og:title`, `og:image`, `og:description`, `og:url` | LI | Official |
| WhatsApp | `og:title`, `og:description`, `og:url` inside `<head>`, non-empty; `<head>` within the first 300 KB of HTML; attribute values quoted | WA, OGXYZ | Official |
| `og:image` URL | absolute (WhatsApp); Discord accepts root-relative only | WA, DC | Official |
| `og:image:secure_url` | the https alternate | OGP, FB-WM | Official |
| `og:image:type` | `image/jpeg`, `image/gif` or `image/png` | FB-WM | Official |
| `og:image:width` / `:height` | declared, so the first share renders at once (Facebook) and Discord need not fetch to measure | FB-IMG, DC | Official |
| `twitter:card` | `summary_large_image` for a large image; Apple and Discord also read it. Owned by the `og-image` step's `og-tags.html`, with `twitter:image:alt`; `twitter:image` is not emitted because it falls back to `og:image` | X, DC, APL | Official |
| `twitter:title` / `description` / `image` | fall back to the `og:` tags; set only when they must differ | X | Official (legacy) |
| `twitter:site` / `twitter:creator` | optional handles | X | Official (legacy) |
| Duplicated tags (Discord) | the first non-empty wins for title, description, site name; `theme-color` is `#RRGGBB` or `#RRGGBBAA` | DC | Official |
| No JavaScript | tags in the served HTML; Apple and Discord run no JS; Apple follows server redirects, not meta redirects | APL, DC | Official |
| Same metadata for every User-Agent | no per-crawler variants | APL | Official |
| Pages behind sign-in | meaningful metadata, never "Sign In" | APL | Official |
| Encoding | the server supports gzip or deflate | FB-WM | Official |
| IPv6 | Facebook's crawler checks AAAA records | FB-FAQ | Official |

## Image Technical

Platform ceilings are Official limits; the adopted size is a Heuristic target below all of them.

| Rule | Requirement | Source | Type |
|---|---|---|---|
| Facebook minimum | 200×200 | FB-IMG | Official |
| Facebook large card floor | 600×315; below it the card is a small square | FB-IMG, FB-FAQ | Official |
| Facebook recommended | at least 1200×630, about 1.91:1 | FB-IMG | Official |
| Facebook file size | at most 8 MB, served within a few seconds | FB-IMG, FB-FAQ | Official |
| Facebook caching | cached by URL: a new image needs a new URL and the old file stays online; existing shares do not update; re-scrape after about 24 h or in the Sharing Debugger; the title freezes after more than 50 interactions | FB-IMG, FB-FAQ, FB-BP | Official |
| X `summary_large_image` | 2:1, minimum 300×157, maximum 4096×4096, under 5 MB; JPG, PNG, WEBP, GIF; GIF shows its first frame; no SVG | X | Official (legacy) |
| LinkedIn | minimum 1200×627, 1.91:1, at most 5 MB; under 401 px wide becomes a thumbnail; JPG, PNG, GIF; refresh in Post Inspector | LI, LI-PI | Official |
| WhatsApp | under 600 KB, width at least 300 px, ratio at most 4:1; best effort | WA | Official |
| WhatsApp 300 KB | a folk value from support threads | none | Heuristic |
| Discord | png, gif, jpg, jpeg, webp, avif; cache about 30 min, `?v=2` refreshes | DC | Official |
| Slack | reads oEmbed, Twitter Card and OG; cache about 30 min | SL | Official |
| Apple Messages | image at least 900 px wide; under 150 px is ignored; icon at least 108 px; page at most 1 MB, resources at most 10 MB | APL | Official |
| Format allow-list | PNG, JPG, WebP, GIF; SVG, AVIF, ICO, HEIC are flagged | UXP | Heuristic |
| Size bands | over 5 MB and over 1 MB are flagged (OGXYZ); 30–400 KB ideal (OGIN) | OGXYZ, OGIN | Heuristic |
| Exact 1200×630 | opengraph.xyz marks exactly 1200×630 good; within 0.05 of 1.91 but not exact is flagged as off; any other ratio is flagged as wrong | OGXYZ | Heuristic |

## Image Content

All Heuristic except the first row.

| Rule | Requirement | Source | Type |
|---|---|---|---|
| Text in the image | Apple advises avoiding text in preview images (unreadable small); the adopted rule keeps a short headline anyway because the checkers flag its absence | APL | Official |
| Headline and call to action | missing both raises "Image is missing conversion text" | OGXYZ | Heuristic |
| Text density | one headline and at most one short line; under 15% of the frame passes, over 30% fails | OGIN | Heuristic |
| Safe area | 32 px margin, X and iOS crop up to 24 px per side (OGIN); at least 60 px padding (SCR); the adopted safe area (§ Adopted Values) is the 60 px side padding, which also clears the 24 px crop | OGIN, SCR | Heuristic |
| Contrast | at least 4.5:1 | OGIN, SCR | Heuristic |
| Colours | 3–4 hues at most, near the site theme colour | OGIN | Heuristic |
| Brand | a small logo or wordmark in a fixed corner | OGIN, SCR | Heuristic |
| Typography | 1–2 weights; check at the smallest preview size | SCR | Heuristic |
| Dark mode | Discord renders previews on dark backgrounds | SCR | Heuristic |
| Fake buttons | button shapes are not clickable and erode trust; write the call to action as text | blog posts | Heuristic |

## Adopted Values

What this skill requires, built from the rows above. A value above a platform ceiling is an Official limit exceeded; above the adopted value only, it is a Heuristic miss.

| Item | Adopted value |
|---|---|
| `og:title` | at most 60 characters, hard cap 70; no site name in it |
| `og:description` | 80–125 characters; under 50 is too short |
| `twitter:title` / `twitter:description` / `twitter:image:alt` | at most 70 / 200 / 420 |
| `og:site_name` | always set |
| Image size | exactly 1200×630 |
| Image format | PNG or JPG, sRGB, opaque background; never SVG or AVIF as `og:image` |
| Image weight | at most 300 KB (heuristic). Platform ceilings: 600 KB WhatsApp, 5 MB X, LinkedIn and Discord, 8 MB Meta |
| Safe area | about 1080×570 centred (60 px left and right, 30 px top and bottom), so X's 2:1 crop and 24 px per-side trims leave the content intact |
| Content | one short, large headline and one call-to-action line taken from the briefing's conversion goal, written as text and never as a button shape; no small body text; text area under 15% as the target and never over 30%; contrast at least 4.5:1; 3–4 brand colours; 1–2 font weights; a small logo in a fixed corner; legible on a dark background |
| Replacing an image | change its URL (`?v=N`) and re-scrape in the Sharing Debugger and Post Inspector after launch |

## Volatile Facts

| Fact | Re-check by | Why it moves |
|---|---|---|
| X card sizes and text caps | open the card markup pages and the large-image page in Sources; if they are gone, search `developer.x.com` and `docs.x.com` for the card documentation | The pages are legacy and not hosted on docs.x.com; reports (unverified) say large cards have shown the title as an overlay on the image since late 2023 |
| Meta image and text rules | FB-IMG, FB-WM, FB-FAQ | Meta revises its sharing documents without notice |
| LinkedIn minimums | LI, LI-PI | Help-centre text changes |
| WhatsApp size limit | WA | Best-effort limit, no hard guarantee; the 300 KB value has no source |
| Discord limits | DC | Byte and character caps are API-documented and can change |
| opengraph.xyz bands and labels | open the tool and read the messages it shows for a test page | Heuristic, read from its page script on 2026-11-30; it can change at any deploy |
| Platform caches | the cache times in the rows above | Not guaranteed; the Sharing Debugger and Post Inspector are the only real refresh |

When a re-check disagrees with a row, patch the row and its verified date here; never copy the number elsewhere.

## Sources

| Key | URL |
|---|---|
| OGXYZ | https://www.opengraph.xyz/ |
| FB-WM | https://developers.facebook.com/docs/sharing/webmasters/ |
| FB-IMG | https://developers.facebook.com/docs/sharing/webmasters/images |
| FB-FAQ | https://developers.facebook.com/docs/sharing/webmasters/faq |
| FB-BP | https://developers.facebook.com/docs/sharing/best-practices/ |
| OGP | https://ogp.me/ |
| X | https://developer.x.com/cards/markup and https://dev.twitter.com/cards/types/summary-large-image (legacy) |
| LI | https://www.linkedin.com/help/linkedin/answer/a521928 |
| LI-PI | https://www.linkedin.com/help/linkedin/answer/a6233775 |
| WA | https://developers.facebook.com/documentation/business-messaging/whatsapp/link-previews/ |
| DC | https://docs.discord.com/developers/link-previews/overview |
| SL | https://api.slack.com/robots |
| APL | https://developer.apple.com/documentation/technotes/tn3156-create-rich-previews-for-messages |
| UXP | https://uxpilot.ai/labs/og-image-checker |
| OGIN | https://oginify.com/og-scorer |
| SCR | https://screenhance.com/blog/og-image-best-practices |
| SC | https://sitechecker.pro (open graph checker) |
| OGIO | https://www.opengraph.io/docs/site-audit |
| SMLER | https://app.smler.io/tools/link-preview |
