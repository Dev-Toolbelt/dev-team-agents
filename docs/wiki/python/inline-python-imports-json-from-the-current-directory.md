# An installer's inline Python imports a `json.py` from the folder it runs in

**Origin:** CLI installer review for ADR-0121, which found `scripts/install-cli.sh` reading JSON with `python3 -c` from a user-chosen directory | 2026-12-18
**Tags:** python, sys.path, current directory, shadowing, json.py, python -I, isolated mode, inline python, install-cli, installer, ADR-0121

> A `python3 -c` call runs with the current directory first on `sys.path`. A `json.py` (or any stdlib name) in that folder shadows the standard module. Every shell script that runs inline Python on a user-controlled directory uses `python3 -I -c`.

---

## What it is

For `python -c`, Python puts the empty string `''` at `sys.path[0]`. That entry means the current working directory. When the installer runs from a folder that holds a file named `json.py`, `import json` loads that file instead of the standard library module. The script then fails in a confusing way, or runs code the user did not expect.

The installer hit this path because it runs from wherever the user launches it, and the user chooses that folder.

## How it works

Isolated mode (`-I`) drops the current directory and the script directory from `sys.path`. It also ignores `PYTHONPATH` and the user site-packages. With `-I`, the standard library is the only source of imports, unless the script adds a path itself.

```bash
python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("current") or "")'
```

The `-I` flag is required on every inline call, not only on the ones that import a module from the project. Pass any project path as an argument and insert it into `sys.path` inside the script, as the Windows entry describes.

## The rule

Use `python3 -I -c` in any shell script that runs inline Python on a directory the user controls, including the current directory.

## Locations fixed in `scripts/install-cli.sh`

| Function | Call | Purpose |
|----------|------|---------|
| `install_framework` | `"$python" -I -c` (pipe) | Reads the activation output |
| `sync_projects` | `"$python" -I -c` | Reads the sync result |
| `hint_current` | `"$python" -I -c` | Reads the installed framework version |
| `hint_current` | `"$python" -I -c` (pipe from `store list --json`) | Reads the `current` field |

The `hint_current` version call also clears empty entries from `sys.path` and inserts the framework's own `scripts/lib` before importing `devteam`.

See [ADR-0121](../../development/adrs/0121-cli-installers-activate-a-newer-bundled-framework-and-sync-reports-every-remedy.md) for the installer behavior that these calls support.
