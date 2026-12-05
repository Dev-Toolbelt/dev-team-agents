# Layout Preview — Payloads and Build Rules

Detail for `../SKILL.md` § Layout Preview Gate (ADR-0093). The gate's rules live there: when it is asked, when it is skipped, who asks and which surface is used. This file holds the question payloads and how each surface is built and stored.

## The Preview Question

Asked once per screen set, in the language of `preferences.json → language`. The first option's description names the surface the asker found.

With the `Artifact` tool:

```json
{
  "questions": [
    {
      "question": "This adds a new checkout screen. Do you want to see a layout preview before I write any code?",
      "header": "Layout preview",
      "multiSelect": false,
      "options": [
        { "label": "Preview first (Recommended)", "description": "I build an HTML mockup with placeholder content and publish it as a private Artifact on your account. Code starts after you approve it." },
        { "label": "Implement directly", "description": "Skip the preview and start implementing." },
        { "label": "Other", "description": "Type your own answer." }
      ]
    }
  ]
}
```

With an image-generation tool, the first description reads instead: "I generate a mockup image with placeholder content and show it here. Code starts after you approve it."

## The Approval Question

Asked after each preview is shown:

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

- **Approve** → store the preview (§ Storage), then spawn with `LAYOUT_PREVIEW: <path> (approved)`.
- **Change** → ask in plain text what to change, rebuild, ask again. After the third revision, the next question is whether to keep revising or implement with the latest version.
- **Implement without preview** → nothing is stored; spawn with `LAYOUT_PREVIEW: skipped`.

## Building the Preview

| Rule | Detail |
|---|---|
| Design source | Resolve the `design-system` doc key (`skills/shared/project-context/SKILL.md` § Doc Layout). When it exists, use its colors, type scale, spacing and components. When it does not, use a neutral layout and say so under the preview |
| Content | Placeholder text, numbers and images only. Never real user data, production records, client assets the user did not ask to include, or secrets. An Artifact leaves the machine for claude.ai, and a stored preview is committed |
| Scope | One preview per screen. Several screens in one request → one preview per screen, each with its own slug |
| Mobile | A mobile screen is drawn at phone width (about 390 px), with its navigation pattern (tab bar, back button) visible |
| Fidelity | Layout, hierarchy and spacing are the point. Real interactions, data fetching and animation are out of scope |

### Artifact surface

Follow the `Artifact` tool's own guidance (its quickstart and the design skill it names) to write the page. Keep the source HTML file: it is the stored copy. Report the Artifact URL to the user with the preview; do not write it into the spawn prompt or the stored file name.

### Image surface

Ask the image tool for a flat UI mockup of the screen, stating the device width and the design-system values. The tool saves the image itself:

- Codex `image_gen`: under `$CODEX_HOME/generated_images/` (`~/.codex` when unset).
- opencode `generate_image`: the path the tool reports.

Show the image in the chat. On `Approve`, copy (never move) the file the tool reported in this session into the store. Use only a path from that tool's own output.

## Storage

| Item | Rule |
|---|---|
| Folder | The `layout-previews` doc-layout key, resolved per § Doc Layout. Today both layouts map it to `docs/design/previews/` |
| File | `<slug>.html` for an Artifact source, `<slug>.png` for an image |
| Slug | The spec's feature filename when the screen comes from a spec (`docs/specs/checkout.md` → `checkout.html`); otherwise a kebab-case screen name (`order-history.png`) |
| Commit | The stored preview is committed with the implementation it guided |

## Spawn Line Examples

```text
LAYOUT_PREVIEW: docs/design/previews/checkout.html (approved)
```

```text
LAYOUT_PREVIEW: skipped
```

The implementation agent treats an approved preview as the visual target: layout, hierarchy and spacing match it, and copy and data come from the spec and the code, never from the placeholders.
