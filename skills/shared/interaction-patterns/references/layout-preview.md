# Layout Preview — Payloads and Examples

Payloads and examples for `../SKILL.md` § Layout Preview Gate (ADR-0096). The rules of the gate live there; this file holds the build procedure, the question payloads, a stored HTML skeleton and the spawn lines.

## Baseline Sources

Read these from the affected screen's code before drafting. They are the ground truth for every value in the preview.

| Source | Take from it |
|---|---|
| Components and templates | Structure, nesting, the order of sections |
| CSS and tokens | Colors, spacing scale, radii, borders, shadows |
| The rendered theme | Light or dark, whichever the app actually renders |
| Typography | Font family, sizes, weights, line heights |
| Icons the screen uses | Inlined as SVG, the same glyphs |

The precedence is in the gate's Build row. Content stays placeholder: copy the structure and the values, never real records.

## Capture

Pick the tool by what the session has: a browser tool, a headless driver, or a screenshot of a local app window. Limits are in the gate's Capture row.

- Capture exists to check fidelity against the real screen. It is reference material, never an input to the preview.
- An agent that views a capture puts it in the model's context. That is why it stays local, is deleted when the gate ends, and why the drafts it informs stay placeholder-only.
- Fallback chain: capture, then screenshots of this screen the user attached, then code only. Say in chat which one was used.

## Fidelity Loop

1. Render the draft locally (a `file://` page needs no server).
2. Compare it side by side with the capture or the user's screenshots of this screen (never another product's image): layout, spacing, type, color, icons.
3. Fix the deviations and compare again. At most 3 passes.
4. Offer the preview and say the remaining deviations in chat.

## CSS-only Interactions

Only interactions the request names. No `<script>`.

| Interaction | Pattern |
|---|---|
| Modal open and close | A card `<a href="#details">`; the modal `<div id="details" class="modal">` is hidden and shown with `.modal:target`; a close `<a href="#">` |
| Selected chip | A radio group: `<input type="radio" name="size" id="s1">` plus `<label for="s1">`; style `input:checked + label` |
| Hover state | `.card:hover { ... }` |

## What Goes in Chat, Not on the Page

The page shows the screen and nothing else: no annotations, legends, captions, change lists or "mockup" banners. In the chat message say which baseline was used, that a neutral layout was used (when it was), what could not be captured, and the deviations that remain.

## The Preview Question

Asked in the language of `preferences.json → language`. The first option's description names the rung the asker found and where the preview goes.

With the `local HTML` rung:

```json
{
  "questions": [
    {
      "question": "This adds a new checkout screen. Do you want to see a layout preview before I write any code?",
      "header": "Layout preview",
      "multiSelect": false,
      "options": [
        { "label": "Preview first (Recommended)", "description": "I build an HTML mockup of the current screen with placeholder content in a git-ignored scratch folder and open it in your browser. It is stored in docs/design/previews/ only if you approve it, and the preview file never leaves this machine. I also take a local screenshot of the running screen to compare against; it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards. Code starts after you approve it." },
        { "label": "Implement directly", "description": "Skip the preview and start implementing." },
        { "label": "Other", "description": "Type your own answer." }
      ]
    }
  ]
}
```

The first description for the other rungs (the screenshot sentence is left out when no capture is planned):

| Rung | First option description |
|---|---|
| `Artifact` | "I build an HTML mockup of the current screen with placeholder content and publish it to claude.ai as a private Artifact on your account, so it leaves this machine. I also take a local screenshot of the running screen to compare against; it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards. Code starts after you approve it." |
| `image` | "I generate a mockup image with placeholder content. The prompt goes to the image provider, which on opencode may be a different vendor than this chat's model. I also take a local screenshot of the running screen to compare against; it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards. Code starts after you approve it." |

## The Capture Question

Asked when no running local app can be captured, in the user's language. Asked only after `Preview first` was chosen. The first option quotes the one direct command the local-environment discovery found, in full, which is what `.dev-team-agents/skills/devops/local-environment/SKILL.md` § Start → Caller's confirmation requires. For any other start (a wrapper, compose, a risky shape, a pre-existing `launch.json` entry, several commands) replace the first sentence of that description with: "I start the app on this machine, reusing it if it is already up. I show you the start commands and ask before running them; /devteam:down stops it."

```json
{
  "questions": [
    {
      "question": "I found no running local app to capture for the comparison. How do you want to proceed?",
      "header": "Capture",
      "multiSelect": false,
      "options": [
        { "label": "Open the app for me (Recommended)", "description": "I start `<the exact command, quoted in full>` on this machine, reusing the app if it is already up; /devteam:down stops it. Then I take a local screenshot of the screen; it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards." },
        { "label": "I opened it — capture now", "description": "You start the app yourself and confirm here; if the capture still fails I continue without it. Then I take a local screenshot of the screen; it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards." },
        { "label": "Continue without capture", "description": "I use the screenshots of this screen you attached, otherwise the screen's code only, and say so in chat." }
      ]
    }
  ]
}
```

## The Approval Question

```json
{
  "questions": [
    {
      "question": "Here is the checkout layout preview. How do you want to proceed?",
      "header": "Preview",
      "multiSelect": false,
      "options": [
        { "label": "Approve", "description": "Store this preview and implement against it." },
        { "label": "Change", "description": "Tell me what to change and I build a new version." },
        { "label": "Implement without preview", "description": "Discard the preview and implement directly." }
      ]
    }
  ]
}
```

## Stored HTML Skeleton

The same file is the `Artifact` page, the `local HTML` page and the stored copy.

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
  <title>Checkout</title>
  <style>
    body { margin: 0; font-family: system-ui, sans-serif; }
    .modal { display: none; position: fixed; inset: 0; background: #fff; }
    .modal:target { display: block; }
  </style>
</head>
<body>
  <main>
    <svg width="120" height="40" role="img" aria-label="Logo placeholder"><rect width="120" height="40" fill="#ddd"/></svg>
    <a href="#details">Order summary</a>
    <div id="details" class="modal"><a href="#">Close</a></div>
  </main>
</body>
</html>
```

## Spawn Line Examples

In order: an approved preview (`development` or `site` layout), an approved `design-screens` folder (`gated` layout, set by `/devteam:sprint`), and no preview.

```text
LAYOUT_PREVIEW: docs/design/previews/checkout.html (approved; visual layout only, copy and data from the spec)
```

```text
LAYOUT_PREVIEW: docs/design/screens/checkout/ (approved; visual layout only, copy and data from the spec)
```

```text
LAYOUT_PREVIEW: skipped
```
