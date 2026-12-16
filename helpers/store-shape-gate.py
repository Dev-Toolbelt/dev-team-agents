#!/usr/bin/env python3
"""Fail when this CLI's store shapes are ahead of the last published desktop app.

A published app goes read-only as soon as ``compat.store_schemas()`` has a key, or a
number, its own ``APP_STORE_SCHEMAS`` does not cover, so the app has to ship first.

"Published" means a GitHub release that is not a draft. Pre-releases count: unsigned
app builds are published as pre-releases and are what users run. A bare ``app-v*`` git
tag does not count, because its build may have failed before anything was attached.
Of the published ones, the highest ``app-vX.Y.Z`` is compared, and its declaration is
read from that tag in git.

Exit codes: 0 covered, 1 the CLI is ahead, 2 the comparison could not be made
(including "no published app-v* release": the gate fails closed).
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

DECLARATION_PATH = "app/src/cli/declaration.ts"
APP_TAG = re.compile(r"app-v(\d+)\.(\d+)\.(\d+)")


class GateError(Exception):
    pass


def run(argv, cwd):
    try:
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GateError("cannot run {}: {}".format(argv[0], exc))
    if done.returncode != 0:
        raise GateError("`{}` failed: {}".format(" ".join(argv), done.stderr.strip()))
    return done.stdout


def published_tags(args):
    if args.published_tags:
        return Path(args.published_tags).read_text(encoding="utf-8").split()
    repo = os.environ.get("GITHUB_REPOSITORY") or "{owner}/{repo}"
    return run(
        ["gh", "api", "--paginate", "repos/{}/releases?per_page=100".format(repo),
         "--jq", ".[] | select(.draft | not) | .tag_name"],
        args.root,
    ).split()


def latest_app_tag(tags):
    found = [(tuple(map(int, m.groups())), t) for t in tags for m in [APP_TAG.fullmatch(t)] if m]
    if not found:
        raise GateError(
            "no published app-vX.Y.Z release was found, so there is nothing to compare with. "
            "Publish the desktop app first, or check that the release listing is readable."
        )
    return max(found)[1]


def parse_declaration(source, origin):
    match = re.search(
        r"\bAPP_STORE_SCHEMAS\b[^=]*=\s*(?:Object\.freeze\(\s*)?\{(.*?)\}", source, re.S
    )
    if not match:
        raise GateError("APP_STORE_SCHEMAS was not found in {}".format(origin))
    body = re.sub(r"/\*.*?\*/|//[^\n]*", "", match.group(1), flags=re.S)
    declared = {}
    for entry in filter(None, (part.strip() for part in body.split(","))):
        pair = re.fullmatch(r"""(['"]?)(\w+)\1\s*:\s*(\d+)""", entry)
        if not pair:
            raise GateError("cannot read the entry {!r} of APP_STORE_SCHEMAS in {}".format(entry, origin))
        declared[pair.group(2)] = int(pair.group(3))
    return declared


def cli_schemas(lib):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(lib))
    try:
        from devteam import compat
    except ImportError as exc:
        raise GateError("cannot import devteam.compat from {}: {}".format(lib, exc))
    return compat.store_schemas()


def gaps(cli, app):
    out = []
    for name, number in sorted(cli.items()):
        if name not in app:
            out.append("{}: CLI is at {}, the app does not declare it".format(name, number))
        elif app[name] < number:
            out.append("{}: CLI is at {}, the app declares {}".format(name, number, app[name]))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
                        help="git checkout that holds the app-v* tags")
    parser.add_argument("--lib", help="directory that contains the devteam package "
                                      "(default: <root>/scripts/lib)")
    parser.add_argument("--published-tags", metavar="FILE",
                        help="published tag names, one per line, instead of asking gh")
    args = parser.parse_args(argv)
    try:
        cli = cli_schemas(Path(args.lib) if args.lib else Path(args.root) / "scripts" / "lib")
        tag = latest_app_tag(published_tags(args))
        spec = "refs/tags/{}:{}".format(tag, DECLARATION_PATH)
        app = parse_declaration(run(["git", "show", spec], args.root), spec)
    except GateError as exc:
        print("store-shape gate could not run: {}".format(exc), file=sys.stderr)
        return 2
    missing = gaps(cli, app)
    if missing:
        print("This CLI writes store shapes that the last published desktop app ({}) "
              "does not support:".format(tag), file=sys.stderr)
        for line in missing:
            print("  - " + line, file=sys.stderr)
        print("Shipping it would put that app in read-only mode. Publish an app version that "
              "declares them in {} first, then re-run.".format(DECLARATION_PATH), file=sys.stderr)
        return 1
    print("OK: {} declares all {} store shapes of this CLI.".format(tag, len(cli)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
