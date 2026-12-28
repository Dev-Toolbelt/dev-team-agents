#!/usr/bin/env python3
"""The locally built macOS files: their manifest, their checks and the draft that carries them.

``helpers/mac-release.sh`` writes ``mac-build.json`` on the maintainer's Mac;
``app-collect-mac`` and ``app-publish`` (release.yml) check what they download against it.
Everything read from a release is untrusted data.

  write         --dir D --version X --commit SHA
  verify        --dir D --version X --commit SHA
  release-state --tag T                      (releases on stdin, one JSON object per line)
  check-assets  --tag T [--dir D] --name N   (releases on stdin; --dir demands exactly the names)
"""

import argparse
import base64
import hashlib
import json
import os
import re
import sys

MANIFEST = "mac-build.json"
FEED = "latest-mac.yml"


class Refused(Exception):
    pass


def built_names(version):
    return ["dev-team-agents-%s.dmg" % version, "dev-team-agents-%s-mac.zip" % version, FEED]


def digest(path, algorithm):
    hasher = hashlib.new(algorithm)
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            hasher.update(block)
    return hasher


def require_files(directory, names):
    for name in names:
        path = os.path.join(directory, name)
        if os.path.islink(path) or not os.path.isfile(path):
            raise Refused("%s is missing" % name)


def parse_feed(text):
    """Only the shape electron-builder writes; anything else is refused, so that this parser
    and the app's YAML parser can never read two different things from one file."""
    top, files, current = {}, [], None
    for line in text.splitlines():
        entry = re.fullmatch(r"  - url: ([A-Za-z0-9._-]+)", line)
        field = re.fullmatch(r"    (sha512|size|blockMapSize): ([A-Za-z0-9+/=]+)", line)
        scalar = re.fullmatch(r"(version|path|sha512): ([A-Za-z0-9.+/=_-]+)", line)
        if entry:
            current = {"url": entry.group(1)}
            files.append(current)
        elif field and current is not None and field.group(1) not in current:
            current[field.group(1)] = field.group(2)
        elif scalar and scalar.group(1) not in top:
            top[scalar.group(1)] = scalar.group(2)
            current = None
        elif line == "files:" and "files" not in top:
            top["files"] = True
        elif re.fullmatch(r"releaseDate: '[0-9T:.Z-]+'", line) and "releaseDate" not in top:
            top["releaseDate"] = True
            current = None
        else:
            raise Refused("%s has an unexpected line: %r" % (FEED, line[:80]))
    return top, files


def check_feed(directory, version):
    dmg, archive, _ = built_names(version)
    with open(os.path.join(directory, FEED), encoding="utf-8") as handle:
        top, files = parse_feed(handle.read())
    if top.get("version") != version:
        raise Refused("%s names version %r, expected %s" % (FEED, top.get("version"), version))
    if sorted(item["url"] for item in files) != sorted([dmg, archive]):
        raise Refused("%s must list exactly %s and %s" % (FEED, archive, dmg))
    for item in files:
        path = os.path.join(directory, item["url"])
        if item.get("sha512") != base64.b64encode(digest(path, "sha512").digest()).decode():
            raise Refused("%s: wrong sha512 for %s" % (FEED, item["url"]))
        if item.get("size") != str(os.path.getsize(path)):
            raise Refused("%s: wrong size for %s" % (FEED, item["url"]))
        if item["url"] == archive and (top.get("path"), top.get("sha512")) != (archive, item["sha512"]):
            raise Refused("%s: path and sha512 must be those of %s" % (FEED, archive))


def write(directory, version, commit):
    require_files(directory, built_names(version))
    check_feed(directory, version)
    manifest = {
        "commit": commit,
        "version": version,
        "notarised": True,
        "sha256": {name: digest(os.path.join(directory, name), "sha256").hexdigest() for name in built_names(version)},
    }
    with open(os.path.join(directory, MANIFEST), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")


def verify(directory, version, commit):
    try:
        require_files(directory, [MANIFEST])
    except Refused:
        raise Refused("%s is missing: the Mac build was not uploaded completely. "
                      "Run helpers/mac-release.sh %s, then re-run the failed jobs." % (MANIFEST, version))
    require_files(directory, built_names(version))
    try:
        with open(os.path.join(directory, MANIFEST), encoding="utf-8") as handle:
            manifest = json.load(handle)
    except ValueError:
        raise Refused("%s is not valid JSON" % MANIFEST)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("sha256"), dict):
        raise Refused("%s has the wrong shape" % MANIFEST)
    if manifest.get("commit") != commit:
        raise Refused("the Mac build is of commit %r, this release is %s" % (str(manifest.get("commit"))[:60], commit))
    if manifest.get("version") != version:
        raise Refused("the Mac build is version %r, this release is %s" % (str(manifest.get("version"))[:60], version))
    if manifest.get("notarised") is not True:
        raise Refused("%s does not say the build is notarised" % MANIFEST)
    if sorted(manifest["sha256"]) != sorted(built_names(version)):
        raise Refused("%s must hold the digests of exactly %s" % (MANIFEST, ", ".join(built_names(version))))
    for name in built_names(version):
        if manifest["sha256"][name] != digest(os.path.join(directory, name), "sha256").hexdigest():
            raise Refused("wrong sha256 for %s" % name)
    check_feed(directory, version)


def the_release(tag, lines):
    """The one draft release of ``tag``, or None. Refuses a published one and duplicates."""
    found = [release for release in (json.loads(line) for line in lines if line.strip())
             if release.get("tag_name") == tag]
    if len(found) > 1:
        raise Refused("%d releases carry the tag %s; delete the extra drafts on GitHub" % (len(found), tag))
    if found and found[0].get("draft") is not True:
        raise Refused("the release %s is already published; it is never changed" % tag)
    return found[0] if found else None


def check_assets(tag, lines, names, directory=None):
    release = the_release(tag, lines)
    if release is None:
        if directory is not None:
            raise Refused("no draft release for %s" % tag)
        return
    assets = {asset["name"]: asset for asset in release.get("assets") or []}
    unexpected = sorted(set(assets) - set(names))
    if unexpected:
        raise Refused("unexpected assets on the draft, remove them first: %r" % unexpected)
    if directory is None:
        return
    missing = sorted(set(names) - set(assets))
    if missing:
        raise Refused("assets missing from the draft: %r" % missing)
    for name in names:
        path = os.path.join(directory, name)
        if assets[name].get("size") != os.path.getsize(path):
            raise Refused("%s on the draft is not the verified file (size)" % name)
        remote = assets[name].get("digest")
        if remote and remote != "sha256:" + digest(path, "sha256").hexdigest():
            raise Refused("%s on the draft is not the verified file (digest)" % name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["write", "verify", "release-state", "check-assets"])
    parser.add_argument("--dir")
    parser.add_argument("--version")
    parser.add_argument("--commit")
    parser.add_argument("--tag")
    parser.add_argument("--name", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        if args.command == "write":
            write(args.dir, args.version, args.commit)
        elif args.command == "verify":
            verify(args.dir, args.version, args.commit)
        elif args.command == "release-state":
            print("draft" if the_release(args.tag, sys.stdin) else "none")
        else:
            check_assets(args.tag, sys.stdin, args.name, args.dir)
    except Refused as refused:
        print("::error::%s" % refused, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
