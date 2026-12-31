# Layout Proposals — Structure

Translate the doc headings into the `language` in `.dev-team-agents/resolved/preferences.json`; keep the order. The pages themselves follow `.dev-team-agents/skills/design/site-prototype/SKILL.md`.

## The `layout-proposals` doc

Committed, short, the durable record. It holds no markup or CSS: the pages live in `layouts/`.

| # | Section | Content |
|---|---|---|
| 1 | Header | Project, date, the reference folder (name only), site type, class prefix, the font notice of `.dev-team-agents/skills/design/site-prototype/SKILL.md` § Fonts |
| 2 | Source map | One row per file in the folder and per project doc used: name, role, how it was used |
| 3 | Directions | One row per direction: id, label, thesis, theme, navigation pattern, what sets it apart, folder |
| 4 | Assumptions | What the client must confirm, each as a checkbox; derived tokens, derived section ids and unverified font packages included |
| 5 | Research | Library entries used, one line each: file and entry number, the principle taken, the direction it informed, whether the link was opened (or why no entry was used). Then external sources actually opened, one line each; sources not reached |
| 6 | Approval | `Pending` until an answer exists. Then: chosen direction (id and label), notes as written by the client, date, and who recorded it (this command, or `/devteam:prototype` from the workflow's approval) |
| 7 | Pages | The Artifact link when published, else the path of `layouts/index.html`; the archived versions are the `layout-proposals-v<N>` / `layouts-v<N>` / `layout-directions-v<N>.json` siblings |

## The viewer — `layouts/index.html`

| Part | Content |
|---|---|
| Top bar | Project name, site type, one tab per direction showing its label, the thesis of the selected one, a Desktop / Mobile toggle |
| Frame | One `<iframe>` loading `direction-<id>/index.html`, 1440px wide (Desktop) or 390px (Mobile), scaled down to fit the window and never up; full page height scrollable inside the frame |
| Bottom | Assumptions to confirm and a line on how to answer (pick a direction, add notes) |

Styles in `shared/viewer.css`, behavior in `shared/scripts/viewer.js`, both under the `site-prototype` rules. The selected tab and frame survive a reload through the URL hash (`#b-mobile`), never storage. The viewer works from disk and once published.

## `direction-<id>/index.html`

The home page of that direction: the full document of `site-prototype` § Markup, with `data-direction="<id>"` on `<html>` so its token block applies, the direction's section CSS from `direction-<id>/sections/`, and paths to `../shared/` and `../assets/`.

## `layout-directions.json`

Beside the doc. The workflow engine reads it to build the approval step and rejects the file when it breaks any rule below.

```json
{"schema": 1, "directions": [
  {"id": "a", "label": "Short label, <= 60 chars", "thesis": "One sentence, <= 240 chars", "folder": "direction-a"}
]}
```

| Field | Rule |
|---|---|
| `schema` | `1` |
| `directions` | 2 to 4 entries, in the viewer's tab order |
| `id` | Matches `^[a-z0-9][a-z0-9-]{0,31}$`, unique |
| `label` | Plain text, at most 60 characters |
| `thesis` | Plain text, one sentence, at most 240 characters |
| `folder` | Exactly `direction-<id>`, and that folder exists |

Plain text only — no HTML, no Markdown: the app shows it as text. Labels and theses match the doc's Directions section word for word. Validate the file with `python3 -X utf8 -c` (`json.load` plus the rules above) before reporting.
