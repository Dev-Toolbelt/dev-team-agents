# Third-Party Skills

Skills written and maintained outside this repository, vendored unchanged so the framework's agents can use them on every provider. Decision record: [ADR-0047](../../docs/development/adrs/0047-third-party-skills-are-vendored-apart-from-the-framework-s-own-and-pinned-by-commit-and-content-hash.md).

| Skill | Upstream | License | Attribution |
|---|---|---|---|
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | `ui-ux-pro-max/LICENSE` |
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Apache-2.0 | `impeccable/LICENSE`, `impeccable/NOTICE.md` |
| `emil-design-eng` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `emil-design-eng/LICENSE` |
| `choreograph` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `choreograph/LICENSE` |
| `improve-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `improve-animations/LICENSE` |
| `review-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `review-animations/LICENSE`. Deprecated in 2.63.0: use `improve-animations` (`review` / `performance`). Still shipped unchanged; removed in 2.64.0. |
| `break-ui` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `break-ui/LICENSE` |
| `mobile-native` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `mobile-native/LICENSE` |
| `animation-performance` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | `animation-performance/LICENSE`. Deprecated in 2.63.0: use `improve-animations` (`review` / `performance`). Still shipped unchanged; removed in 2.64.0. |
| `stop-slop` | [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) | MIT | `stop-slop/LICENSE` |
| `security-audit` | [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) | MIT | `security-audit/LICENSE` |
| `modern-web-guidance` | [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) | Apache-2.0 | `modern-web-guidance/LICENSE` |

The pinned commit, upstream path and content hash of each one are in `sources.json`.

## Rules

- **Outside references are not vendored.** Design and frontend references (a video, link, image, repository, PDF or folder) are analysed and rewritten as original text. A new vendored skill needs the user's separate, explicit decision (ADR-0047).
- **Never edit a vendored folder.** Each one must match the hash recorded in `sources.json`; a local change belongs upstream or in your project's own skills.
- A skill pinned at `path: "."` (its repository root) vendors everything not in `exclude`. When you bump its pin, add any new non-skill top-level file to `exclude` and review the vendored diff.
- `impeccable` ships as instructions only: its launcher and the engine binary it downloads are deliberately left out.
- `modern-web-guidance` ships as Markdown only. Its command-line tool is an unpinned npm package that is never run: agents read `guides/` directly, and `scripts/hooks/pre-tool-use/03c-modern-web-guidance-guard.sh` refuses the attempt. Its Baseline statuses are those of the pinned commit, so bump the pin when they matter.
- Agents load these skills through the routing skill of their category: `skills/design/third-party-design-skills/SKILL.md` for design, `skills/shared/third-party-writing-skills/SKILL.md` for writing, `skills/security/third-party-security-skills/SKILL.md` for security, `skills/architecture/third-party-web-skills/SKILL.md` for the web platform. The routing skill also limits what their scripts may run and which upstream rules apply.

The Emil Kowalski skills reference siblings that are not vendored (`animate-expo`, `gestures`, `pick-ui-library`, `prototype`). Vendoring one of them is a decision of its own, reviewed like any other.
