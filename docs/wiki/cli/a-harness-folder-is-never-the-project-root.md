# A harness folder is never the project root

**Origin:** Windows folder picker offered `.dev-team-agents` as a project; outside git the CLI resolved the harness folder as the root | 2026-12-16
**Tags:** cli, project root, resolve_root, .dev-team-agents, project.json, bind, migrate, folder picker, projectFolderFor, home root, filesystem root, path unbind, machine merge

> `.dev-team-agents`, or any path inside it, is the harness and never a project. Resolve it to its parent before use, and refuse a parent that is the home folder or a filesystem root.

---

## What it is

Outside a git repository, with no `project.json` above it, `resolve_root` returned the folder it was given. Choosing the harness folder therefore bound the harness itself as a project. The app's folder picker also offered the harness folder as the suggested project.

## How it works

- `scripts/lib/devteam/project.py` never returns a `.dev-team-agents` folder, or a path inside one, as the project root. `bind` and `migrate` run the same guard before any write.
- The CLI refuses a project root that is the home folder or a filesystem root.
- Unbinding a path inside `.dev-team-agents` is handled as its own case.
- `app/src/main/projectDirectory.ts` (`projectFolderFor`) maps a choice inside the harness to its parent. When that parent is the home folder or a root, it returns the choice unchanged, so the CLI refuses it visibly instead of accepting a rewritten path.

## Gotchas

- A guard in the app alone is not enough: the CLI must refuse the same paths, because `devteam` is also run from a terminal.

## Source References

- `scripts/lib/devteam/project.py`, `app/src/main/projectDirectory.ts`
- `docs/development/plan-windows-upgrade-fixes.md` (P2)
