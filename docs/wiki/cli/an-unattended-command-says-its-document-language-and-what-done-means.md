# An unattended command says its document language and what done means

**Origin:** Live runs of the `static-site` workflow's SEO guide step, where the guide came out in English for a `pt-BR` project and the run ended on `needs-input` | 2026-11-29
**Tags:** language policy, document language, seo-guide, client-briefing, output language, unattended-result, needs-input, Open Items

> A document the client reads is written in the project's `language`, and a guide that was written is a finished run even when it lists decisions for the client; both rules must be stated in the command, not only in a reference file.

---

## What it is

Two rules for an unattended command that writes a client-level document (`client-briefing`, `seo-guide`). Unit tests did not catch either one. Both appeared only in live runs of the new SEO guide step.

## Part 1: the document language

The project-wide rule is that generated documents are in English. The exception is an explicit request for another language. Running the command is that request, because the client reads the result.

| Rule | Where it lives |
|------|----------------|
| Default: documents are in English, with one exception for an explicit request | `skills/shared/project-context/SKILL.md` § Language Policy |
| Output language is the `language` in `.dev-team-agents/resolved/preferences.json` | `commands/seo-guide.md` (Plan Gate, item 1) |
| The spawn prompt names that language and says the whole document is written in it | `commands/seo-guide.md` (spawn step) |
| The guide is in the output language, every part of it, and ties the exception to the command | `skills/design/seo-optimization/references/seo-guide-structure.md` (opening paragraph) |

Before the fix, `seo-specialist` wrote the guide in English twice for a `pt-BR` project. A line in the reference saying "write in the output language" was not enough. The command had to name the language in the spawn prompt, and tie the rule to the policy's own exception.

## Part 2: what "done" means

The guide lists decisions only the client can make: AI-crawler policy, target engines, anything marked as a decision. Those are not blockers. They are content for the client to answer later.

- A guide that was written ends on `<!-- unattended-result: done -->`, however long its Open Items are.
- `<!-- unattended-result: needs-input -->` is only for a run that could not write the guide.

Before the fix, the run ended on `needs-input` because of the client decisions. The workflow shows that as a stopped step.

| Rule | Where it lives |
|------|----------------|
| Decisions are recorded as open; nothing is decided for the client | `commands/seo-guide.md` § Unattended run (table) |
| Written guide equals `done`; `needs-input` only when the guide was not written | `commands/seo-guide.md` § Unattended run (paragraph after the table) |
| The marker contract for all unattended commands | `skills/shared/interaction-patterns/SKILL.md` § Unattended Run |

## Gotchas

- A reference file is not enough to change a command's behaviour. Put the rule in the command that runs it.
- A language rule that only says "in the project's language" loses to the default English rule. Name the exception and the spawn prompt.
- Do not invent a `needs-input` path for a document that was already written. Open decisions belong in the document.

## References

- `skills/shared/project-context/SKILL.md` (§ Language Policy)
- `commands/seo-guide.md` (spawn step, § Unattended run)
- `skills/design/seo-optimization/references/seo-guide-structure.md` (opening paragraph, final checklist)
- `skills/shared/interaction-patterns/SKILL.md` (§ Unattended Run)
