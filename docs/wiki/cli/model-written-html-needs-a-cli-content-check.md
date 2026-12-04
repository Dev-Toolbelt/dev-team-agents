# A model-written file that a step commits needs a CLI content check

**Origin:** Social share image step, `og-tags.html` in the `static-site` workflow | 2026-11-30
**Tags:** project_step, html_problem, meta-tags, og-tags.html, icon-links, webmanifest, png signature, commit check, https URL, dirty-directory rule

> A skill instruction alone does not keep a model-written file safe to commit. The CLI must check its content before the step commits it.

---

## What it is

A workflow step can commit and push a file that a model wrote. The opt-in `"html": "meta-tags"` check in `project_step.html_problem` runs before the commit, the same way it checks SVG files.

## How it works

1. The step writes `og-tags.html`.
2. `commit_paths` calls `html_problem(data, "meta-tags")`.
3. The file is committed only when every line is one escaped `og:` or `twitter:` meta tag, with no indentation, blank line, BOM or control character (ZWJ, ZWNJ and soft hyphen are allowed inside a `content` value), at most 20 lines, LF or CRLF with at most one final line break, and every URL-valued property is `https://`.

## Other modes and checks

- `icon-links` runs on every `.html` file of the logo-kit commit. Each line is one icon `<link>` or the `theme-color` meta tag. The href stays under `/icones/`, its extension matches the `rel`, and the `type` matches the extension.
- `webmanifest` checks `site.webmanifest`: five keys, each icon with four keys and a local `.png` name, no BOM, at most 8 KB.
- `image_problem` checks that a `.png` or `.ico` starts with its file signature. It runs on every workflow commit and on `workflow export`.
- `workflow export` runs the same checks again, because the working files may change after the commit.

## Gotchas

- A whole-file substring check for `data:` or `javascript:` rejected harmless text such as "metadata:". Check the structure of each line instead.
- A rejected file is not committed. It stays dirty, and the dirty-directory rule then blocks the step's next run.
- Test a rejection and an acceptance case for every new check.
- A check on raw bytes must read the file as written: reject blank or padded lines and control or format characters instead of stripping them.

## References

- `scripts/lib/devteam/project_step.py` (`html_problem`, `commit_paths`)
- `skills/design/og-image/SKILL.md` (§ Output)
