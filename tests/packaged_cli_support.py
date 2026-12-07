"""What every packaged CLI layout must be able to do, asserted the same way for each one.

The Windows installer, the Homebrew formula and ``install-cli.sh`` each lay the CLI out without the
framework tree around it. ``assert_packaged_cli`` runs a layout's CLI as a subprocess, from a
directory outside the repository and with an isolated interpreter (no ``PYTHONPATH``, no user site),
so a file the layout lacks cannot be found by accident in the checkout.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

WORKFLOWS = {"project": {"static-site"}, "tool": {"design-system", "logo-kit", "seo-guide"}}

#: Run inside the layout's ``scripts/lib`` with ``-I``: the routing template and both rule blocks,
#: rendered from wherever the packaged ``instruction_setup`` finds its core files.
_RENDER = """
import json, sys
sys.path.insert(0, sys.argv[1])
from devteam import instruction_setup as s
template = s.routing_template()
blocks = {n: s.block_template(n) for n in s.RULE_BLOCKS}
print(json.dumps({"core": str(s.CORE_ROOT), "template": template, "blocks": blocks,
                  "options": sorted(s.template_options(template)), "agents": len(s.known_agents())}))
"""


def _env(home, tmp):
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp / "fakehome"),
        "USERPROFILE": str(tmp / "fakehome"),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "DEVTEAM_HOME": str(home),
        "DEVTEAM_SKIP_TOOLS": "1",
    }


def assert_packaged_cli(case, command, scripts_dir, tmp):
    """``command`` is the argv prefix that runs the layout's CLI; ``scripts_dir`` its ``scripts``."""
    tmp = Path(tmp)
    (tmp / "fakehome").mkdir(exist_ok=True)
    home = tmp / "devteam-home"
    home.mkdir(exist_ok=True)
    env = _env(home, tmp)
    for kind, names in WORKFLOWS.items():
        args = ["workflow", "list", "--json"] + (["--kind", "tool"] if kind == "tool" else [])
        done = subprocess.run(
            list(command) + args, cwd=str(tmp), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=120,
        )
        case.assertEqual(done.returncode, 0, "{}: {}\n{}".format(kind, done.stdout, done.stderr))
        body = json.loads(done.stdout)
        case.assertEqual(body.get("problems", []), [], kind)
        case.assertEqual({w["name"] for w in body["workflows"]}, names, kind)
    done = subprocess.run(
        [sys.executable, "-I", "-c", _RENDER, str(Path(scripts_dir) / "lib")], cwd=str(tmp), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60,
    )
    case.assertEqual(done.returncode, 0, done.stderr)
    rendered = json.loads(done.stdout)
    case.assertEqual(Path(rendered["core"]).resolve(), (Path(scripts_dir) / "core").resolve())
    case.assertIn("## dev-team-agents", rendered["template"])
    case.assertIn("INACTIVE_AGENTS", rendered["options"])
    case.assertEqual(sorted(rendered["blocks"]), ["commit-rule", "pre-compact-auto-summary"])
    case.assertGreater(rendered["agents"], 5)
