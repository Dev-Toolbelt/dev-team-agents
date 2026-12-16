# The embedded Python on Windows ignores PYTHONPATH

**Origin:** Windows upgrade path, `migrate` failing with opencode and codex | 2026-12-16
**Tags:** windows, embedded Python, ._pth, PYTHONPATH, sys.path, ModuleNotFoundError, No module named 'devteam', migrate, opencode, codex, installer, python3, isolated mode, -I, sys.path.insert, argv, Windows CLI

> On the Windows CLI's embedded Python, `PYTHONPATH` does nothing and the script's own folder is not on `sys.path`. A shell script that imports `devteam` must put the lib folder on `sys.path` itself, from an argument.

---

## What it is

The Windows CLI ships an embedded Python distribution. Its `._pth` file switches the interpreter into isolated path mode. In that mode Python does not read the `PYTHONPATH` environment variable, and it does not add the script's directory or the working directory to `sys.path`. Only the paths listed in the `._pth` file and the standard library remain.

Every shipped installer runs `python3` to import `devteam` from `scripts/lib`. Before commit `b914b3f`, the installers did this:

```bash
PYTHONPATH="$SOURCE_DIR/scripts/lib${PYTHONPATH:+:$PYTHONPATH}" python3 - "$PROJECT_ROOT" <<'PYEOF'
from devteam.instruction_setup import sync_compact_rule
```

On Windows the import fails. `migrate` for opencode and codex then exits with:

```
ModuleNotFoundError: No module named 'devteam'
```

## How it works

Pass the lib path as an argument and insert it into `sys.path` before the first import:

```bash
python3 - "$SOURCE_DIR/scripts/lib" "$PROJECT_ROOT" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
from devteam.instruction_setup import sync_compact_rule

sync_compact_rule(*sys.argv[2:])
PYEOF
```

The same pattern appears in `scripts/hooks/session-start.sh`. The path travels as `sys.argv`, so the shell never interpolates it into Python source. A `PYTHONPATH=` prefix on the `python3` line is not used anywhere in shipped scripts.

## Gotchas

- `PYTHONPATH` looks correct on POSIX and in the developer's shell, so the bug only shows on a Windows runner or a Windows user's machine.
- `python -I` drops `PYTHONPATH` too, so it is not a way to test the fix on Linux. The test uses a `PYTHONPATH` value and checks that `devteam` still imports only through the argument.
- Do not "fix" this by setting `PYTHONPATH` in the environment of the child process. The embedded interpreter ignores it either way.
- The static check rejects any shipped script that puts `PYTHONPATH=` in front of `python3`, `python`, or `"$python"`. A line that only sets `PYTHONPATH` in a comment is not flagged.

## References

- `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `scripts/install.sh`, `scripts/install-cli.sh`: the argv pattern
- `scripts/hooks/session-start.sh`: the reference pattern
- `tests/test_installers_embedded_python.py`: `test_the_interpreter_ignores_pythonpath`, `test_every_provider_installer_imports_devteam`, and `test_no_shipped_script_prefixes_python_with_pythonpath`
- `.github/workflows/windows-cli.yml`: the Windows smoke job that binds a project with every provider on the embedded Python
- `docs/development/reuse-guidelines.md`: the registry rule for script-to-Python imports
- `docs/wiki/windows/python-reads-cp1252.md`: another Windows-only Python difference
