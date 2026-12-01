# A model-written file that a step commits needs a CLI content check

**Origin:** Social share image step, `og-tags.html` in the `static-site` workflow | 2026-11-30
**Tags:** project_step, html_problem, meta-tags, og-tags.html, commit check, og:image, https URL, data: substring, javascript:, dirty-directory rule

> A skill instruction alone does not keep a model-written file safe to commit. The CLI must check its content before the step commits it.

---

## What it is

A workflow step can commit and push a file that a model wrote. The opt-in `"html": "meta-tags"` check in `project_step.html_problem` runs before the commit, the same way it checks SVG files.

## How it works

1. The step writes `og-tags.html`.
2. `commit_paths` calls `html_problem(data, "meta-tags")`.
3. The file is committed only when every non-empty line is one escaped `og:` or `twitter:` meta tag and every URL-valued property is `https://`.

## Gotchas

- A whole-file substring check for `data:` or `javascript:` rejected harmless text such as "metadata:". Check the structure of each line instead.
- A rejected file is not committed. It stays dirty, and the dirty-directory rule then blocks the step's next run.
- Test a rejection and an acceptance case for every new check.

## References

- `scripts/lib/devteam/project_step.py` (`html_problem`, `commit_paths`)
- `skills/design/og-image/SKILL.md` (§ Output)
