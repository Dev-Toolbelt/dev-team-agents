"""The session-start update check's version comparison and message.

A plain string inequality used to decide there was an update: a local build ahead of
the release was offered a downgrade, and a project on the release was offered an
"update" to it, because the tag carries a "v" the stored version does not.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

LIB = REPO_ROOT / "scripts" / "hooks" / "lib" / "update-check.sh"

# macOS ships bash 3.2 as /bin/bash, and the hooks must run on it; test it too when present.
SHELLS = ["bash"] + (["/bin/bash"] if os.path.exists("/bin/bash") else [])


def bash(script, *args, shell="bash"):
    return subprocess.run(
        [shell, "-c", '. "$0"; ' + script, str(LIB), *args],
        capture_output=True, text=True, check=False,
    )


@requires_bash()
class IsNewerTest(unittest.TestCase):
    def is_newer(self, current, latest):
        answers = {bash('uc_is_newer "$1" "$2"', current, latest, shell=sh).returncode == 0 for sh in SHELLS}
        self.assertEqual(len(answers), 1, "shells disagree on {} vs {}".format(current, latest))
        return answers.pop()

    def test_a_newer_release_is_an_update(self):
        for current, latest in [
            ("2.48.0", "v2.49.0"),
            ("2.48.9", "v2.48.10"),
            ("2.9.0", "v2.10.0"),
            ("2.99.99", "v3.0.0"),
            ("2.48.0-rc1", "v2.48.1"),
            ("2.08.0", "v2.9.0"),
            ("2.48.0+build.7", "v2.48.1"),
        ]:
            with self.subTest(current=current, latest=latest):
                self.assertTrue(self.is_newer(current, latest))

    def test_the_same_version_is_not_an_update_with_or_without_the_v(self):
        for current, latest in [("2.48.0", "v2.48.0"), ("2.48.0", "2.48.0"), ("v2.48.0", "v2.48.0"), ("2.48.0", "v02.048.00")]:
            with self.subTest(current=current, latest=latest):
                self.assertFalse(self.is_newer(current, latest))

    def test_an_install_ahead_of_the_release_is_never_offered_a_downgrade(self):
        for current, latest in [("2.49.0-dev.1", "v2.48.0"), ("2.48.900", "v2.48.0"), ("3.0.0", "v2.99.99"), ("2.10.0", "v2.9.0")]:
            with self.subTest(current=current, latest=latest):
                self.assertFalse(self.is_newer(current, latest))

    def test_an_unparseable_version_raises_nothing(self):
        for current, latest in [
            ("unknown", "v2.48.0"),
            ("2.48.0", "garbage"),
            ("2.48", "v2.49.0"),
            ("", "v2.49.0"),
            ("2.48.0", "v2.49.0.1"),
            ("2.48.0", "v99999999999999999999.0.0"),
        ]:
            with self.subTest(current=current, latest=latest):
                self.assertFalse(self.is_newer(current, latest))

    def test_a_release_is_newer_than_its_own_pre_release_and_never_the_reverse(self):
        # Semver precedence, the order `versions.sort_key` uses: 2.49.0-dev.1 < 2.49.0.
        self.assertTrue(self.is_newer("2.48.0-rc1", "v2.48.0"))
        self.assertTrue(self.is_newer("2.49.0-dev.1", "v2.49.0"))
        self.assertFalse(self.is_newer("2.49.0", "v2.49.0-dev.1"))
        self.assertFalse(self.is_newer("2.49.0-dev.1", "v2.49.0-dev.2"))
        self.assertFalse(self.is_newer("2.49.0+build.7", "v2.49.0"))

    def test_a_hostile_version_never_reaches_arithmetic_evaluation(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        marker = tmp / "pwned"
        for hostile in ["a[$(touch {})]".format(marker), "1.2.3[$(touch {})]".format(marker), "1.2.$(touch {})".format(marker)]:
            with self.subTest(hostile=hostile):
                self.assertFalse(self.is_newer("2.48.0", hostile))
                self.assertFalse(self.is_newer(hostile, "v2.49.0"))
        self.assertFalse(marker.exists())

    def test_a_strict_mode_caller_is_not_aborted_and_nothing_leaks(self):
        for sh in SHELLS:
            with self.subTest(shell=sh):
                out = bash('set -euo pipefail; uc_is_newer 2.48.900 v2.48.0 || true; '
                           'uc_is_newer x y || true; echo "ok:${major-unset}:${c1-unset}"', shell=sh).stdout
                self.assertEqual(out.strip(), "ok:unset:unset")


@requires_bash()
class MessageTest(unittest.TestCase):
    def test_the_available_notice_names_the_new_version_without_the_v(self):
        expected = {
            "en": "Version 2.49.0 available! Click here to update.",
            "pt-BR": "Versão 2.49.0 disponível! Clique aqui para atualizar.",
            "es": "¡Versión 2.49.0 disponible! Haz clic aquí para actualizar.",
            "fr": "Version 2.49.0 available! Click here to update.",
        }
        for lang, text in expected.items():
            with self.subTest(lang=lang):
                out = bash('uc_message available "$1" "$2" "$3"', lang, "2.48.0", "v2.49.0").stdout
                self.assertEqual(out, text)

    def test_the_applied_notice_names_the_new_version(self):
        expected = {"en": "App updated to 2.49.0!", "pt-BR": "App atualizado para 2.49.0!", "es": "¡App actualizada a 2.49.0!"}
        for lang, text in expected.items():
            with self.subTest(lang=lang):
                out = bash('uc_message updated "$1" "$2" "$3"', lang, "2.48.0", "v2.49.0").stdout
                self.assertEqual(out, text)


if __name__ == "__main__":
    unittest.main()
