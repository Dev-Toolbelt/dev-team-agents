"""The locally built Mac release: its checks, its script and its signing report (ADR-0134).

`mac_release.py` is run as the workflow runs it, over real files. `helpers/mac-release.sh`
runs whole, copied into a throwaway repository whose CI helpers are stubs, with fake `gh`,
`security`, `xcrun`, `codesign`, `ditto`, `uname`, `node` and `npm` first on PATH: nothing
is signed and no network is used. The script takes only git and python3 from the machine.
`app/build/after-build.cjs` runs under the real node over an empty or fabricated output
folder.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT

HELPER = REPO_ROOT / ".github" / "scripts" / "release" / "mac_release.py"
AFTER_BUILD = REPO_ROOT / "app" / "build" / "after-build.cjs"
NODE = shutil.which("node")

VERSION = "1.2.3"
COMMIT = "a" * 40
TAG = "app-v" + VERSION
DMG = "dev-team-agents-%s.dmg" % VERSION
ZIP = "dev-team-agents-%s-mac.zip" % VERSION
FEED = "latest-mac.yml"
MANIFEST = "mac-build.json"
BUILT = [DMG, ZIP, FEED]


def b64sha512(data):
    return base64.b64encode(hashlib.sha512(data).digest()).decode()


def feed_text(directory):
    """latest-mac.yml in the shape electron-builder writes it."""
    lines = ["version: " + VERSION, "files:"]
    for name in (ZIP, DMG):
        data = (directory / name).read_bytes()
        lines += ["  - url: " + name, "    sha512: " + b64sha512(data), "    size: %d" % len(data)]
    lines += ["    blockMapSize: 12", "path: " + ZIP, "sha512: " + b64sha512((directory / ZIP).read_bytes()),
              "releaseDate: '2026-01-02T03:04:05.000Z'"]
    return "\n".join(lines) + "\n"


def helper(*args, stdin=""):
    return subprocess.run([sys.executable, "-I", str(HELPER)] + [str(a) for a in args], input=stdin,
                          capture_output=True, text=True, timeout=60)


class BuiltFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        (self.dir / DMG).write_bytes(b"dmg bytes")
        (self.dir / ZIP).write_bytes(b"zip bytes!")
        self.put_feed(feed_text(self.dir))
        done = helper("write", "--dir", self.dir, "--version", VERSION, "--commit", COMMIT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.manifest = json.loads((self.dir / MANIFEST).read_text(encoding="utf-8"))

    def put_feed(self, text):
        (self.dir / FEED).write_bytes(text.encode("utf-8"))

    def put_manifest(self, **changes):
        (self.dir / MANIFEST).write_text(json.dumps(dict(self.manifest, **changes)), encoding="utf-8")

    def verify(self, version=VERSION, commit=COMMIT):
        return helper("verify", "--dir", self.dir, "--version", version, "--commit", commit)

    def refused(self, message, **options):
        done = self.verify(**options)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("::error::", done.stderr)
        self.assertIn(message, done.stderr)


class VerifyTest(BuiltFiles):
    def test_a_complete_set_is_accepted(self):
        self.assertIs(self.manifest["notarised"], True)
        self.assertEqual(sorted(self.manifest["sha256"]), sorted(BUILT))
        done = self.verify()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_each_wrong_digest_is_refused(self):
        for name in BUILT:
            with self.subTest(name):
                self.put_manifest(sha256=dict(self.manifest["sha256"], **{name: "0" * 64}))
                self.refused("wrong sha256 for " + name)

    def test_a_file_changed_after_the_manifest_is_refused(self):
        (self.dir / DMG).write_bytes(b"dmg bytez")
        self.refused("wrong sha256 for " + DMG)

    def test_another_commit_or_version_is_refused(self):
        self.refused("is of commit", commit="b" * 40)
        self.refused("is missing", version="1.2.4")
        self.put_manifest(version="1.2.4")
        self.refused("is version")

    def test_notarised_must_be_exactly_true(self):
        for value in (False, "true", 1, None):
            with self.subTest(value=value):
                self.put_manifest(notarised=value)
                self.refused("does not say the build is notarised")

    def test_a_missing_manifest_says_how_to_recover(self):
        (self.dir / MANIFEST).unlink()
        self.refused("not uploaded completely")

    def test_an_invalid_manifest_is_refused(self):
        for text, message in (("{", "is not valid JSON"), ("[]", "wrong shape"),
                              (json.dumps(dict(self.manifest, sha256=[])), "wrong shape")):
            with self.subTest(text=text[:10]):
                (self.dir / MANIFEST).write_text(text, encoding="utf-8")
                self.refused(message)

    def test_extra_or_missing_digest_names_are_refused(self):
        digests = self.manifest["sha256"]
        for changed in (dict(digests, extra="0"), {k: v for k, v in digests.items() if k != DMG}):
            with self.subTest(names=sorted(changed)):
                self.put_manifest(sha256=changed)
                self.refused("digests of exactly")

    def test_a_missing_file_is_refused(self):
        for name in BUILT:
            with self.subTest(name):
                data = (self.dir / name).read_bytes()
                (self.dir / name).unlink()
                self.refused(name + " is missing")
                (self.dir / name).write_bytes(data)

    def test_a_symlink_is_refused_even_with_the_right_content(self):
        for name in BUILT + [MANIFEST]:
            with self.subTest(name):
                real = self.dir / (name + ".real")
                os.rename(self.dir / name, real)
                try:
                    os.symlink(real, self.dir / name)
                except (OSError, NotImplementedError):
                    self.skipTest("symlinks are not available")
                self.refused("is missing")
                (self.dir / name).unlink()
                os.rename(real, self.dir / name)


class FeedTest(BuiltFiles):
    """The manifest is made to agree with each bad feed, so only the feed check can refuse."""

    def with_feed(self, text):
        self.put_feed(text)
        digests = dict(self.manifest["sha256"], **{FEED: hashlib.sha256(text.encode("utf-8")).hexdigest()})
        self.put_manifest(sha256=digests)

    def test_each_defect_of_the_feed_is_refused(self):
        good = feed_text(self.dir)
        zip_sha, dmg_sha = b64sha512((self.dir / ZIP).read_bytes()), b64sha512((self.dir / DMG).read_bytes())
        other = b64sha512(b"other")
        cases = {
            "wrong sha512 of the zip": (good.replace("    sha512: " + zip_sha, "    sha512: " + other),
                                        "wrong sha512 for " + ZIP),
            "wrong sha512 of the dmg": (good.replace(dmg_sha, other), "wrong sha512 for " + DMG),
            "wrong size": (good.replace("size: 9\n", "size: 8\n"), "wrong size for " + DMG),
            "wrong version": (good.replace("version: " + VERSION, "version: 9.9.9"), "names version"),
            "extra file": (good.replace("files:\n", "files:\n  - url: evil.zip\n"), "must list exactly"),
            "file listed twice": (good.replace("files:\n", "files:\n  - url: %s\n" % ZIP), "must list exactly"),
            "duplicate top key": (good + "version: " + VERSION + "\n", "unexpected line"),
            "duplicate field": (good.replace("    size: 9\n", "    size: 9\n    size: 9\n"), "unexpected line"),
            "unexpected line": (good + "stagingPercentage: 5\n", "unexpected line"),
            "path is the dmg": (good.replace("path: " + ZIP, "path: " + DMG), "path and sha512 must be those"),
            "top sha512 is not the zip's": (good.replace("\nsha512: " + zip_sha, "\nsha512: " + dmg_sha),
                                            "path and sha512 must be those"),
        }
        for name, (text, message) in cases.items():
            with self.subTest(name):
                self.assertNotEqual(text, good, "the case must change the feed")
                self.with_feed(text)
                self.refused(message)
        self.with_feed(good)
        self.assertEqual(self.verify().returncode, 0)

    def test_write_refuses_a_bad_feed_and_leaves_no_manifest(self):
        (self.dir / MANIFEST).unlink()
        self.put_feed(feed_text(self.dir) + "extra: 1\n")
        done = helper("write", "--dir", self.dir, "--version", VERSION, "--commit", COMMIT)
        self.assertEqual(done.returncode, 1)
        self.assertFalse((self.dir / MANIFEST).exists())


def release(draft=True, assets=(), tag=TAG):
    return json.dumps({"tag_name": tag, "draft": draft, "assets": list(assets)}, separators=(",", ":"))


class ReleaseStateTest(BuiltFiles):
    NAMES = [MANIFEST] + BUILT

    def asset(self, name, **changes):
        data = (self.dir / name).read_bytes()
        return dict({"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()},
                    **changes)

    def state(self, *releases):
        return helper("release-state", "--tag", TAG, stdin="".join(r + "\n" for r in releases))

    def check(self, releases, verify_files=True, names=None):
        args = ["check-assets", "--tag", TAG]
        if verify_files:
            args += ["--dir", self.dir]
        for name in names or self.NAMES:
            args += ["--name", name]
        return helper(*args, stdin="".join(r + "\n" for r in releases))

    def test_release_state(self):
        for releases, expected in (((), "none"), ((release(tag="app-v9.9.9"),), "none"),
                                   ((release(),), "draft")):
            with self.subTest(expected=expected, releases=len(releases)):
                done = self.state(*releases)
                self.assertEqual((done.returncode, done.stdout), (0, expected + "\n"), done.stderr)

    def test_a_published_release_and_two_drafts_are_refused(self):
        for releases, message in (((release(draft=False),), "already published"),
                                  ((release(), release()), "2 releases carry the tag"),
                                  ((release(), release(draft=False)), "2 releases carry the tag")):
            with self.subTest(message):
                for done in (self.state(*releases), self.check(releases, verify_files=False)):
                    self.assertEqual((done.returncode, done.stdout), (1, ""))
                    self.assertIn(message, done.stderr)

    def test_the_exact_verified_files_are_accepted(self):
        done = self.check([release(assets=[self.asset(n) for n in self.NAMES])])
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_an_absent_digest_falls_back_to_the_size(self):
        for absent in ({"digest": None}, {"digest": ""}):
            with self.subTest(absent=absent):
                assets = [self.asset(n, **absent) for n in self.NAMES]
                self.assertEqual(self.check([release(assets=assets)]).returncode, 0)
        assets = [{"name": n, "size": self.asset(n)["size"]} for n in self.NAMES]
        self.assertEqual(self.check([release(assets=assets)]).returncode, 0)

    def test_each_difference_from_the_verified_files_is_refused(self):
        good = [self.asset(n) for n in self.NAMES]
        cases = {
            "unexpected assets": good + [{"name": "evil.sh", "size": 1}],
            "assets missing": good[1:],
            "(size)": [self.asset(MANIFEST, size=1)] + good[1:],
            "(digest)": [self.asset(MANIFEST, digest="sha256:" + "0" * 64)] + good[1:],
        }
        for message, assets in cases.items():
            with self.subTest(message):
                done = self.check([release(assets=assets)])
                self.assertEqual(done.returncode, 1)
                self.assertIn(message, done.stderr)

    def test_without_a_directory_only_unexpected_assets_are_refused(self):
        self.assertEqual(self.check([release()], verify_files=False).returncode, 0)
        self.assertEqual(self.check([], verify_files=False).returncode, 0)
        done = self.check([release(assets=[{"name": "evil.sh"}])], verify_files=False)
        self.assertIn("unexpected assets", done.stderr)

    def test_no_draft_fails_the_final_check(self):
        done = self.check([])
        self.assertEqual(done.returncode, 1)
        self.assertIn("no draft release", done.stderr)


# ── helpers/mac-release.sh ──────────────────────────────────────────────────

PEM = "-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n-----END PUBLIC KEY-----"
NODE_VERSION = "24.21.0"
IDENTITY = "A" * 40
LINE = '  %d) %s "Developer ID Application: Someone (TEAM000000)"'
SECRETS = ("GH_TOKEN", "GITHUB_TOKEN", "NPM_TOKEN", "NODE_AUTH_TOKEN", "CSC_LINK", "CSC_KEY_PASSWORD",
           "APPLE_ID", "APPLE_APP_SPECIFIC_PASSWORD", "APPLE_TEAM_ID", "APPLE_API_KEY", "SSH_AUTH_SOCK")

# State and logs live in {t}; a file named there switches a fake to failing.
SHIMS = {
    "uname": "echo Darwin",
    "security": "cat {t}/identities",
    "xcrun": 'echo "xcrun $*" >>{t}/calls\ncase "$1" in notarytool) [ ! -f {t}/fail-profile ] ;; esac',
    "codesign": 'echo "codesign $*" >>{t}/calls\n[ ! -f {t}/fail-codesign ]',
    "ditto": 'mkdir -p "$4/Fake.app"',
    "node": ('if [ "$1" = --version ]; then echo v' + NODE_VERSION + '; exit 0; fi\n'
             'env >{t}/env.node\necho "node $*" >>{t}/calls'),
    "npm": ('echo "npm $*" >>{t}/calls\ncase "$1" in\n'
            ' ci) env >{t}/env.ci; mkdir -p node_modules/.bin; cp {t}/electron-builder node_modules/.bin/ ;;\n'
            ' run) env >{t}/env.build ;;\nesac'),
}

BUILDER = """#!{python}
import base64, hashlib, json, os, sys
t = {t!r}
with open(t + "/env.package", "w") as f:
    f.write("".join("%s=%s\\n" % kv for kv in os.environ.items()))
with open(t + "/calls", "a") as f:
    f.write("electron-builder " + " ".join(sys.argv[1:]) + "\\n")
if os.path.exists(t + "/fail-signing"):
    sys.exit(1)
os.makedirs("release")
def put(name, data):
    with open("release/" + name, "wb") as f:
        f.write(data)
    return base64.b64encode(hashlib.sha512(data).digest()).decode(), len(data)
lines = ["version: {version}", "files:"]
digests = {{}}
for name in ({zip!r}, {dmg!r}):
    digests[name], size = put(name, name.encode())
    lines += ["  - url: " + name, "    sha512: " + digests[name], "    size: %d" % size]
lines += ["path: " + {zip!r}, "sha512: " + digests[{zip!r}]]
put("latest-mac.yml", ("\\n".join(lines) + "\\n").encode())
state = "signed" if os.path.exists(t + "/not-notarised") else "signed-notarised"
put("signing-status.json", json.dumps({{"mac": state}}).encode())
"""

# A fake of the few `gh` calls the release script and app-publish make. `release.json` holds
# the one release of the tag; a `fail-<verb>` file makes that call fail.
GH = """#!{python}
import hashlib, json, os, sys
t = {t!r}
args = sys.argv[1:]
with open(t + "/gh.log", "a") as f:
    f.write(" ".join(args) + "\\n")
path = t + "/release.json"
def load():
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)
def save(value):
    with open(path, "w") as f:
        json.dump(value, f)
def fail(name):
    if os.path.exists(t + "/fail-" + name):
        sys.exit("gh: forced failure: " + name)
current = load()
if args[:2] == ["variable", "list"]:
    fail("variable")
    print("CN=Publisher")
elif args[0] == "api" and "/commits/" in " ".join(args):
    with open(t + "/tag-sha") as f:
        print(f.read().strip())
elif args[0] == "api":
    fail("api")
    if current:
        print(json.dumps(current, separators=(",", ":")))
elif args[1] == "create":
    save({{"tag_name": args[2], "draft": True, "assets": []}})
elif args[1] == "upload":
    fail("upload")
    files = [a for a in args[3:] if a != "--clobber"]
    if "--repo" in files:
        del files[files.index("--repo"):files.index("--repo") + 2]
    for name in files:
        with open(name, "rb") as f:
            data = f.read()
        base = os.path.basename(name)
        current["assets"] = [a for a in current["assets"] if a["name"] != base]
        current["assets"].append({{"name": base, "size": len(data),
                                  "digest": "sha256:" + hashlib.sha256(data).hexdigest()}})
    save(current)
elif args[1] == "delete-asset":
    current["assets"] = [a for a in current["assets"] if a["name"] != args[3]]
    save(current)
elif args[1] == "view":
    print("true" if current["draft"] else "false")
elif args[1] == "edit":
    if "--draft=false" in args:
        fail("publish")
        current["draft"] = False
        save(current)
elif args[1] != "download":
    sys.exit("gh: unexpected " + " ".join(args))
"""


def executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@unittest.skipUnless(os.name == "posix" and BASH, "a macOS script whose fakes here are #! scripts")
class ScriptTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.t = Path(temp.name).resolve()
        for name in ("shim", "home", "tmp"):
            (self.t / name).mkdir()
        quoted = shlex.quote(str(self.t))
        for name, body in SHIMS.items():
            executable(self.t / "shim" / name, "#!/bin/sh\n" + body.replace("{t}", quoted) + "\n")
        values = dict(python=sys.executable, t=str(self.t), version=VERSION, zip=ZIP, dmg=DMG)
        executable(self.t / "electron-builder", BUILDER.format(**values))
        executable(self.t / "shim" / "gh", GH.format(**values))
        real_git = shlex.quote(shutil.which("git"))
        # The script wants a github.com origin; the repository's real one is a local path.
        executable(self.t / "shim" / "git",
                   '#!/bin/sh\nif [ "$*" = "remote get-url origin" ]; then echo https://github.com/acme/thing.git\n'
                   'else exec %s "$@"; fi\n' % real_git)
        self.say("identities", LINE % (1, IDENTITY))
        self.env = {
            "PATH": str(self.t / "shim") + os.pathsep + os.environ["PATH"],
            "HOME": str(self.t / "home"), "TMPDIR": str(self.t / "tmp"), "LANG": "en_US.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        self.repo = self.t / "repo"
        self.git("init", "-q", "--bare", str(self.t / "remote.git"), cwd=self.t)
        self.git("init", "-q", str(self.repo), cwd=self.t)
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        for path in ("helpers/mac-release.sh", ".github/scripts/release/mac_release.py"):
            self.write(path, (REPO_ROOT / path).read_text(encoding="utf-8"))
        self.write("helpers/mac-gate.sh", 'echo "gate $*" >>%s/calls\n[ ! -f %s/fail-gate ]' % (quoted, quoted))
        self.write(".github/scripts/ci/ci_runs.py",
                   "import os, sys\nopen(%r, 'a').write('ci ' + ' '.join(sys.argv[1:]) + '\\n')\n"
                   "sys.exit(os.path.exists(%r))" % (str(self.t / "calls"), str(self.t / "fail-ci")))
        self.write(".github/scripts/release/verify-mac-notarised.sh",
                   'echo "verify $1" >>%s/calls\n[ ! -f %s/fail-verify ]' % (quoted, quoted))
        self.write("app/package.json", json.dumps({"version": VERSION}))
        self.write("app/.nvmrc", NODE_VERSION)
        self.write("packaging/cli-update-public-key.pem", PEM)
        self.commit("base")
        self.git("remote", "add", "origin", str(self.t / "remote.git"))
        self.git("push", "-q", "origin", "main")
        self.head = self.git("rev-parse", "HEAD")

    def say(self, name, text=""):
        (self.t / name).write_text(text + "\n", encoding="utf-8")

    def read(self, name):
        path = self.t / name
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write(self, relative, text):
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    def git(self, *args, cwd=None):
        done = subprocess.run(["git"] + list(args), cwd=str(cwd or self.repo), env=self.env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def run_script(self, *args, **extra):
        done = subprocess.run([BASH, str(self.repo / "helpers" / "mac-release.sh")] + list(args or (VERSION,)),
                              cwd=str(self.repo), env=dict(self.env, **extra), capture_output=True,
                              text=True, timeout=180, stdin=subprocess.DEVNULL)
        done.output = done.stdout + done.stderr
        return done

    def ok(self, *args, **extra):
        done = self.run_script(*args, **extra)
        self.assertEqual(done.returncode, 0, done.output)
        return done

    def refused(self, message, *args, built=False, **extra):
        done = self.run_script(*args, **extra)
        self.assertNotEqual(done.returncode, 0, done.output)
        self.assertIn(message, done.output)
        self.assertEqual("npm ci" in self.read("calls"), built, done.output)
        self.assert_nothing_written()
        return done

    def assert_nothing_written(self):
        for verb in ("release create", "release upload", "release delete-asset", "release edit"):
            self.assertNotIn(verb, self.read("gh.log"))

    def seen(self, name):
        return dict(line.split("=", 1) for line in self.read(name).splitlines() if "=" in line)

    def put_release(self, **fields):
        self.say("release.json", json.dumps(dict({"tag_name": TAG, "draft": True, "assets": []}, **fields)))

    def test_a_release_uploads_the_manifest_last_and_leaks_nothing_into_the_build(self):
        self.ok(**dict.fromkeys(SECRETS, "leak"))
        self.assert_no_secret_reached_the_build()
        log = self.read("gh.log").splitlines()
        uploads = [line for line in log if line.startswith("release upload")]
        self.assertEqual(len(uploads), 2)
        for name in BUILT:
            self.assertIn("/" + name, uploads[0])
        self.assertNotIn(MANIFEST, uploads[0])
        self.assertIn("/" + MANIFEST, uploads[1])
        create = [line for line in log if line.startswith("release create")]
        self.assertEqual(len(create), 1)
        for flag in ("--draft", "--prerelease", "--target " + self.head):
            self.assertIn(flag, create[0])
        self.assertIs(json.loads(self.read("release.json"))["draft"], True)
        ci = [line for line in self.read("calls").splitlines() if line.startswith("ci ")][0]
        for part in ("wait-green", "--sha " + self.head, "--workflow ci.yml", "--branch main"):
            self.assertIn(part, ci)
        out = self.repo / ".git" / "mac-release" / "out" / VERSION
        self.assertEqual(json.loads((out / MANIFEST).read_text(encoding="utf-8"))["commit"], self.head)
        self.assertEqual(self.git("tag"), "", "the script never creates the tag")
        self.assertEqual(os.listdir(self.t / "tmp"), [], "the work folder is removed")

    def assert_no_secret_reached_the_build(self):
        for stage in ("env.ci", "env.build", "env.node", "env.package"):
            with self.subTest(stage):
                seen = self.seen(stage)
                self.assertTrue(seen)
                self.assertEqual(sorted(set(seen) & set(SECRETS)), [])
                self.assertNotIn("leak", seen.values())
        for stage in ("env.ci", "env.build", "env.node"):
            seen = self.seen(stage)
            self.assertNotEqual(seen["HOME"], self.env["HOME"], stage)
            self.assertEqual([k for k in seen if k.startswith(("CSC_", "APPLE_"))], [], stage)
        package = self.seen("env.package")
        self.assertEqual(package["HOME"], self.env["HOME"], "the login keychain is found through HOME")
        self.assertEqual(package["CSC_NAME"], IDENTITY)
        self.assertEqual(package["APPLE_KEYCHAIN_PROFILE"], "devteam-notary")
        self.assertIn("--mac --publish never --config.mac.forceCodeSigning", self.read("calls"))

    def test_the_profile_keychain_and_identity_overrides_reach_the_packaging(self):
        self.say("identities", LINE % (1, IDENTITY) + "\n" + LINE % (2, "B" * 40))
        self.ok(MAC_RELEASE_IDENTITY="B" * 40, APPLE_KEYCHAIN_PROFILE="other", APPLE_KEYCHAIN="/k")
        package = self.seen("env.package")
        self.assertEqual((package["CSC_NAME"], package["APPLE_KEYCHAIN_PROFILE"], package["APPLE_KEYCHAIN"]),
                         ("B" * 40, "other", "/k"))
        self.assertIn("notarytool history --keychain-profile other --keychain /k", self.read("calls"))

    def test_each_release_precondition_refuses_and_a_dry_run_only_warns(self):
        old = self.head
        self.write("later", "x")
        self.commit("later")
        self.git("push", "-q", "origin", "main")
        with self.subTest("ci"):
            self.say("fail-ci")
            self.refused("is not green")
            (self.t / "fail-ci").unlink()
        with self.subTest("gate"):
            self.say("fail-gate")
            self.refused("no macOS gate pass")
            (self.t / "fail-gate").unlink()
        with self.subTest("local tag"):
            self.git("tag", TAG, old)
            self.refused("a local tag %s points at %s" % (TAG, old))
            self.git("tag", "-d", TAG)
        with self.subTest("remote tag"):
            self.git("tag", "-a", TAG, "-m", "r", old)
            self.git("push", "-q", "origin", TAG)
            self.git("tag", "-d", TAG)
            self.refused("is already on origin at " + old)
        with self.subTest("main"):
            self.git("push", "-q", "origin", ":refs/tags/" + TAG)
            self.write("unpushed", "x")
            self.commit("local only")
            self.refused("is not on origin/main")
        self.git("tag", TAG, old)
        self.git("push", "-q", "origin", TAG)
        self.say("fail-ci")
        self.say("fail-gate")
        done = self.ok(VERSION, "--dry-run")
        for message in ("is not on origin/main", "is not green", "no macOS gate pass",
                        "is already on origin at " + old, "a local tag %s points at %s" % (TAG, old)):
            self.assertRegex(done.output, "dry run, ignored: .*" + message)
        self.assert_nothing_written()

    def test_an_annotated_tag_on_the_commit_is_accepted_and_an_old_manifest_goes_first(self):
        self.git("tag", "-a", TAG, "-m", "r")
        self.git("push", "-q", "origin", TAG)
        # The same identity listed by two keychains is still one identity.
        self.say("identities", LINE % (1, IDENTITY) + "\n" + LINE % (2, IDENTITY))
        self.put_release(assets=[{"name": MANIFEST}])
        self.ok()
        log = [line.split()[1] for line in self.read("gh.log").splitlines() if line.startswith("release ")]
        self.assertEqual(log, ["delete-asset", "upload", "upload"])

    def test_a_published_release_and_a_second_draft_are_refused_before_building(self):
        self.put_release(draft=False)
        self.refused("is already published")

    def test_an_unreadable_release_list_is_not_read_as_no_release(self):
        self.say("fail-api")
        self.refused("could not list the releases")

    def test_a_version_that_is_not_the_packages_is_refused_even_dry(self):
        for args in (("9.9.9",), ("9.9.9", "--dry-run")):
            self.refused("says %s, not 9.9.9" % VERSION, *args)
        self.refused("not a version", "1.2")

    def test_identity_and_profile_refuse_with_and_without_dry_run(self):
        two = LINE % (1, IDENTITY) + "\n" + LINE % (2, "B" * 40)
        cases = (("no valid Developer ID Application identity", "     0 valid identities found"),
                 ("several Developer ID Application identities", two))
        for dry in ((VERSION,), (VERSION, "--dry-run")):
            for message, listing in cases:
                with self.subTest(message=message, args=dry):
                    self.say("identities", listing)
                    self.refused(message, *dry)
            with self.subTest("profile", args=dry):
                self.say("identities", LINE % (1, IDENTITY))
                self.say("fail-profile")
                self.refused("notarytool profile 'devteam-notary' does not work", *dry)
                (self.t / "fail-profile").unlink()

    def test_unreadable_repository_variables_stop_the_build(self):
        self.say("fail-variable")
        self.refused("could not read the repository variables")

    def test_a_commit_without_the_key_is_refused(self):
        (self.repo / "packaging" / "cli-update-public-key.pem").unlink()
        self.commit("no key")
        self.git("push", "-q", "origin", "main")
        self.refused("has no packaging/cli-update-public-key.pem")

    def test_a_dry_run_builds_and_uploads_nothing(self):
        self.put_release(draft=False)
        done = self.ok(VERSION, "--dry-run")
        self.assertIn("nothing was uploaded", done.output)
        self.assertIn("npm run build", self.read("calls"))
        self.assert_nothing_written()
        self.assertNotIn("api ", self.read("gh.log"))

    def test_a_failed_build_or_check_uploads_nothing(self):
        for flag, message in (("fail-signing", "packaging, signing or notarisation failed"),
                              ("not-notarised", "not reported as signed and notarised"),
                              ("fail-verify", "the dmg did not verify"),
                              ("fail-codesign", "fails codesign --verify")):
            with self.subTest(flag):
                self.say(flag)
                self.refused(message, built=True)
                (self.t / flag).unlink()
                (self.t / "calls").unlink()

    def test_an_unexpected_asset_on_the_draft_stops_the_upload(self):
        self.put_release(assets=[{"name": "evil.sh"}])
        self.refused("fix the draft", built=True)

# ── app/build/after-build.cjs ───────────────────────────────────────────────

MAC_VARS = ("CSC_LINK", "CSC_KEY_PASSWORD", "CSC_NAME", "APPLE_KEYCHAIN_PROFILE", "APPLE_ID",
            "APPLE_APP_SPECIFIC_PASSWORD", "APPLE_TEAM_ID", "APPLE_API_KEY", "APPLE_API_KEY_ID",
            "APPLE_API_ISSUER")
# `process.platform` is pinned so that the verdict does not depend on the host.
RUN_HOOK = ("Object.defineProperty(process,'platform',{value:process.argv[3]});"
            "require(process.argv[1])({outDir:process.argv[2],artifactPaths:[],"
            "platformToTargets:new Map([[{name:'mac'},[]]])})")
APPLE_ID = {"APPLE_ID": "a", "APPLE_APP_SPECIFIC_PASSWORD": "b", "APPLE_TEAM_ID": "c"}
CSC = {"CSC_LINK": "x", "CSC_KEY_PASSWORD": "y"}


@unittest.skipUnless(NODE, "node is not installed")
class AfterBuildTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)

    def hook(self, credentials, platform="linux", path=None):
        env = {k: v for k, v in os.environ.items() if k not in MAC_VARS}
        env.update(credentials)
        if path:
            env["PATH"] = str(path) + os.pathsep + env["PATH"]
        done = subprocess.run([NODE, "-e", RUN_HOOK, str(AFTER_BUILD), str(self.out), platform], env=env,
                              capture_output=True, text=True, timeout=60)
        status = self.out / "signing-status.json"
        done.status = json.loads(status.read_text(encoding="utf-8"))["mac"] if status.exists() else None
        return done

    def test_no_credentials_reports_unsigned_without_failing(self):
        for credentials in ({}, {"CSC_LINK": "x"}, {"CSC_NAME": "  "}, APPLE_ID):
            with self.subTest(credentials=sorted(credentials)):
                done = self.hook(credentials)
                self.assertEqual((done.returncode, done.status), (0, "unsigned"), done.stderr)
                self.assertIn("UNSIGNED, UNNOTARISED BUILD", done.stderr)

    def test_an_unverified_build_fails_when_notarisation_was_asked_for(self):
        for credentials in ({"APPLE_KEYCHAIN_PROFILE": "p"}, {"CSC_NAME": "n", "APPLE_KEYCHAIN_PROFILE": "p"},
                            dict(CSC, **APPLE_ID)):
            with self.subTest(credentials=sorted(credentials)):
                done = self.hook(credentials)
                self.assertNotEqual(done.returncode, 0, done.stderr)
                self.assertIn("signing and notarisation credentials were provided", done.stderr)

    def test_a_signing_identity_alone_requires_a_signature(self):
        for credentials in ({"CSC_NAME": "n"}, CSC):
            with self.subTest(credentials=sorted(credentials)):
                done = self.hook(credentials)
                self.assertNotEqual(done.returncode, 0, done.stderr)
                self.assertIn("signing credentials were provided, but the build is unverified", done.stderr)

    @unittest.skipUnless(os.name == "posix", "the fake codesign and xcrun are #! scripts")
    def test_the_keychain_form_is_verified_by_inspecting_the_app(self):
        (self.out / "mac-universal" / "Fake.app").mkdir(parents=True)
        shim = self.out / "shim"
        shim.mkdir()
        executable(shim / "codesign", "#!/bin/sh\necho 'Authority=Developer ID Application: x'\n")
        keychain = {"CSC_NAME": "n", "APPLE_KEYCHAIN_PROFILE": "p"}
        executable(shim / "xcrun", "#!/bin/sh\nexit 0\n")
        done = self.hook(keychain, "darwin", shim)
        self.assertEqual((done.returncode, done.status), (0, "signed-notarised"), done.stderr)
        self.assertIn("VERIFIED SIGNED", done.stderr)
        executable(shim / "xcrun", "#!/bin/sh\nexit 1\n")
        done = self.hook(keychain, "darwin", shim)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("but the build is signed:", done.stderr)
        done = self.hook(CSC, "darwin", shim)
        self.assertEqual((done.returncode, done.status), (0, "signed"), done.stderr)
        self.assertIn("signed but NOT notarised", done.stderr)


if __name__ == "__main__":
    unittest.main()
