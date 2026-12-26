# ADR-0128: End-of-activity messages follow one standard recalled by a per-prompt line

**Date:** 2026-12-25
**Status:** Accepted
**Deciders:** user, dev-team-agents maintainers
**Relates to:** [ADR-0115](0115-replies-and-sub-agent-reports-use-plain-language-delivered-without-growing-every-prefix.md) (plain language), [ADR-0113](0113-agents-emit-no-run-banner-and-execution-evidence-is-the-spawn-result-and-the-trace.md) (Agents table), [ADR-0065](0065-routing-block-marker-bumps-upgrade-unedited-installed-sections-through-the-health-check.md) (routing block), [ADR-0048](0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md) (per-prompt context)
**Applies to:** `skills/shared/output-format/references/closing-message.md`, `scripts/hooks/user-prompt-submit/07-closing-format.sh`

## Context

The message that closes a task varies from session to session. The model improvises its sections,
because no rule defines them. `output-format` has a Delivery Confirmation Heading, but it covers
only deliveries and did not reach the session the user reported. `plan-mode`, `orchestration`,
`worktree` and `commands/architect.md` each define a weaker close of their own.

The rule has to reach the main conversation on claude, opencode and codex, including projects whose
routing block is missing or old, and it has to hold in long sessions.

## Decision

1. **One home.** `skills/shared/output-format/references/closing-message.md` owns the format:
   section order, limits, icons, `en` and `pt-BR` labels, variants and the final question. This ADR
   does not repeat it. A small task closes with a title and one to three lines, no sections.
2. **One line per prompt.** `scripts/hooks/user-prompt-submit/07-closing-format.sh` prints one
   `[DEVTEAM:CLOSING]` line with the section order and the path of the reference file.

   | Provider | Delivery |
   |---|---|
   | claude, codex | The hook's stdout is added to the context |
   | opencode | It drops that stdout, so the plugin has to relay the line, as it already does for `[DEVTEAM:LANGUAGE]` |

   The line is for the session the user reads. It is not relayed to an opencode child session, and
   the hook prints nothing in an unattended run or when the reference file is not installed.

3. **Older formats point to the home.** They keep only what is theirs: `plan-mode` the total time,
   `orchestration` the Agents table and `NOT RUN`, `audit` its report body. The worktree summary
   becomes the "Where it is" line. The Agents table still has no Model column (ADR-0113).
4. **The question is asked once.** It goes through the question tool, or a numbered list without
   one. When the host app has its own next-step box, the question goes there and is not repeated.
   When a review or visual gate applies, the gate is the question.
5. **Out of scope.** CLI output, review findings, the autopilot morning report and reports that
   belong to a command keep their formats. The routing block is unchanged.

## Fit with earlier decisions

- **ADR-0115** delivered plain language without growing every prefix. This decision leaves the
  instruction files unchanged but departs from that intent: it adds a line of about 590 characters,
  roughly 130 to 150 tokens (estimate, not measured), to every prompt, including prompts that end
  with no closing message. On claude and codex each line also stays in the history, so 50 prompts
  carry about 6,500 to 7,500 tokens until a compaction. We accept this because the model must recall
  the order at the end of a turn, and the routing line does not reach every project. The full rule
  stays in the file. Plain language still governs the wording; the closing format becomes one of its
  exempt formats.
- **Why the line is explicit about markup.** With a shorter line that only named the sections, real
  sessions wrote bold labels and no headings, and marked unverified work ✅. The explicit line fixed
  both. The check was two tasks on Claude Code, not a benchmark. The section labels are printed in
  the project's language (`en`, `pt-BR` or `es`, otherwise English), because a rerun in a pt-BR
  project wrote English headings when the line only asked for the user's language next to English
  names.
- **ADR-0065** rejected a per-prompt line for the delivery heading, because the hook runs before
  the reply and spends tokens on prompts that need no heading. Both points remain true. The choice
  differs here because the standard covers the end of any task, not a few deliveries. ADR-0065's
  own decision, how marker bumps upgrade installed blocks, is unchanged.

- **ADR-0048** sends hook pointers and hints through one channel, and rejected each feature writing
  to the context on its own. This hook does print directly, with its own opencode capture, as
  `[DEVTEAM:LANGUAGE]` does: it is fixed framework text repeated on every prompt, while the channel
  shows each hint once per session and caps the delivery.

## Consequences

**Positive:** one definition to change; the same close on every provider; projects with no routing
block or an old one get it with a framework update.

**Negative:** the per-prompt cost above. Until its next marker bump, the routing block still
describes only the delivery heading, which is narrower than the standard.

**Accepted limits:**

- The line guides the model and does not guarantee the format. Nothing checks the final message.
- On claude and codex, a compaction in the middle of a turn can drop the line until the next
  prompt. opencode keeps it per session and adds it to the system prompt again.
- Tests can prove that the line reaches each provider, not that the model follows it. Real closes
  are checked by hand.
- opencode 2.x (seen on 2.5.1) refused to load the devteam plugin at all ("Plugin must export a
  default definition with an id and an effect or setup function"), so the line did not reach that
  version. Resolved by [ADR-0129](0129-one-opencode-plugin-file-serves-1x-and-2x-through-one-default-export.md): the plugin now exports a default object that 2.x loads.

**Risks:** a host app may fold the text written before the question. Mitigation: the question
repeats the result in a few words, as the reference file requires. The manual check on the Claude
app is still pending.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Routing block only | Many bound projects have no block or an older one |
| Session-start text only | opencode discards it, and the rule fades in long sessions |
| `Stop` hook that validates the close | It acts after the message and forces a repeat |
| Editing every command that has a "Hand off" line | Duplicates the rule; those lines already fit the "Next step" section |
