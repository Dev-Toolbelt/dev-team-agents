# A control inside a heading renames the heading

**Origin:** Inline project title editor in Project Settings, where tests looking for the heading name failed | 2026-12-02
**Tags:** aria-label, aria-describedby, h2, accessible name, heading name, sr-only, toHaveTextContent, EditableProjectTitle

> An `aria-label` on a button inside an `h2` replaces that part of the heading's accessible name, so describe the action with `aria-describedby` instead.

---

## What it is

The inline title editor (`app/src/renderer/screens/EditableProjectTitle.tsx`) shows the project name as a heading with an edit button beside it. The heading's accessible name is built from its content, so the button's label becomes part of the name.

## How it works

| Element | Attribute | Effect |
|---------|-----------|--------|
| Button inside `h2` with `aria-label` | `aria-label` | Replaces the button's text in the heading name |
| Button inside `h2` with `aria-describedby` | `aria-describedby` | Keeps the heading name; the description is read separately |
| Hidden span outside the `h2` | `hidden` | Holds the action text that `aria-describedby` points to |
| `h2` while editing | `sr-only` | Keeps the heading id and the focus ref without showing the title twice |

## Gotchas

- The settings heading became "<name>, rename · Settings" after the `aria-label` change. Tests looking for "<name> · Settings" failed.
- A hidden span placed inside the `h2` still counts in `textContent`, so `toHaveTextContent` sees it. Put the hidden span outside the heading.
- While editing, the `sr-only` heading keeps the heading id and the focus ref. Keep both when changing that branch.

## References

- `app/src/renderer/screens/EditableProjectTitle.tsx`
- ADR-0086 § 4 for the inline title
