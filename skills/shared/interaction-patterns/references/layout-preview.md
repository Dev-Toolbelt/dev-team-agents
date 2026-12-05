# Layout Preview — Payloads and Examples

Payloads and examples for `../SKILL.md` § Layout Preview Gate (ADR-0096). Every rule of the gate lives there; this file holds only the question payloads, a stored HTML skeleton and the spawn lines.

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
        { "label": "Preview first (Recommended)", "description": "I write an HTML mockup with placeholder content to a git-ignored scratch folder and open it in your browser. It is stored in docs/design/previews/ only if you approve it, and nothing leaves this machine. Code starts after you approve it." },
        { "label": "Implement directly", "description": "Skip the preview and start implementing." },
        { "label": "Other", "description": "Type your own answer." }
      ]
    }
  ]
}
```

The first description for the other rungs:

| Rung | First option description |
|---|---|
| `Artifact` | "I build an HTML mockup with placeholder content and publish it to claude.ai as a private Artifact on your account, so it leaves this machine. Code starts after you approve it." |
| `image` | "I generate a mockup image with placeholder content. The prompt goes to the image provider, which on opencode may be a different vendor than this chat's model. Code starts after you approve it." |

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
  <title>Checkout — layout preview</title>
  <style>
    body { margin: 0; font-family: system-ui, sans-serif; }
  </style>
</head>
<body>
  <main>
    <svg width="120" height="40" role="img" aria-label="Logo placeholder"><rect width="120" height="40" fill="#ddd"/></svg>
  </main>
</body>
</html>
```

## Spawn Line Examples

In order: an approved preview (`development` layout), an approved `design-screens` folder (`gated` layout, set by `/devteam:sprint`), and no preview.

```text
LAYOUT_PREVIEW: docs/design/previews/checkout.html (approved; visual layout only, copy and data from the spec)
```

```text
LAYOUT_PREVIEW: docs/design/screens/checkout/ (approved; visual layout only, copy and data from the spec)
```

```text
LAYOUT_PREVIEW: skipped
```
