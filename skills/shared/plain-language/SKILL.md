---
name: plain-language
description: Plain-language replies and reports — reading effort, output budget, exemptions, audit.
disable-model-invocation: true
---

# Plain Language

The rule lowers the effort it takes to read a reply and leaves the depth of the idea alone. A reader who shares the team's vocabulary should get the point on the first pass, with no word they have to look up and no sentence they have to read twice.

## Rule

- Common words over formal ones: "use" over "leverage", "start" over "initiate", "about" over "approximately".
- One idea per sentence. A long sentence is fine when it reads in one breath; split the one that stacks clauses.
- Concrete over abstract: name the file, the command, the number, the case. One example beats a paragraph of definition.
- Active voice when the actor matters: "the hook blocks the push", not "the push is blocked".
- Cut filler words and hedges that change nothing.

## Technical Audience

Code identifiers, paths, commands, flags, error text, product names and the terms the user already uses stay as they are, never paraphrased. Jargon the reader shares stays. Jargon they may not share gets a short gloss the first time, or a common word in its place. No reading-grade target applies.

## Output Budget

- Lead with the answer or the result. Context comes after, only if it changes what the reader does.
- One sentence per fact.
- Do not restate the request, narrate steps the tool calls already show, or close with a recap of what was just said.
- A report says what changed, what was decided and why, and what the reader must act on. Nothing else beyond the two bullets below.
- **Details later, never hidden.** After the result and what the reader must do, leave out detail that changes neither, and say in one line where it is: a file, the diff, or "ask for X". In a long list show the five items that matter most, then the total and where the rest is. A list the reader asked for, or must act on item by item, stays complete. So does a sub-agent's report, because its caller cannot ask for more.
- **Never left for later:** a failure, a risk, a caveat that changes a decision, anything unverified, a pending question. State a cause only when the evidence shows it; otherwise say it is not known yet.

## Do Not Over-correct

No baby talk and no loss of nuance. Keep the caveat that changes a decision, the condition under which a claim holds, and every number. Shorter is the side effect, not the goal: a reply that drops a fact the reader needed is wrong, however short.

## Exempt Formats

These stay exactly as their owners define them; the rule governs only the prose around them:

- findings tables and `review-result` markers (`.dev-team-agents/skills/shared/review-result/SKILL.md`)
- the Delivery Confirmation Heading and the closing-message format (`output-format` § Delivery Confirmation Heading; `output-format` `references/closing-message.md`): title, section labels, final question
- `output verbatim` passthroughs and the `[DEVTEAM:SESSION_BANNER]` echo
- plan-template sections and `## Open Decisions` blocks
- code, diffs, commands and quoted errors

## How It Composes

| Rule | Owns |
|---|---|
| `.dev-team-agents/skills/shared/ai-writing-signs/SKILL.md` | What never appears in prose. Not repeated here |
| `output-format` | Markdown structure |
| `comments-policy` | Code comments |
| Language preference | Which language. Plain words in that language, not English words dropped into a Portuguese reply. Documents stay English per the Language Policy |

## Writing and Audit

To write: draft, then reread and lighten the two or three heaviest sentences. To review someone's prose, check each item and cite the sentence that fails it:

1. The first sentence carries the answer or the result.
2. No sentence holds two ideas that would read better as two sentences.
3. No formal word where a common one exists; no unexplained term the reader may not share.
4. No restated request, step narration or closing recap.
5. Every fact, number, caveat and exempt format from the source is still present and unchanged.
