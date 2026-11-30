"""Minor QA findings: the resend hint (F2), the test-seam environment (F5), a disabled provider (F6)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from auth_support import EMAIL, AuthTestCase  # noqa: E402

from devteam import auth_oauth as oauth  # noqa: E402

WAIT_HINT = "wait a minute"


class ResendHintTest(AuthTestCase):
    def test_otp_start_message_tells_the_user_to_wait_a_minute(self):
        code, body, _ = self.run_json("auth", "otp", "start", "--email", EMAIL)
        self.assertEqual(code, 0, body)
        self.assertIn(WAIT_HINT, body["message"].lower())

    def test_password_reset_send_code_output_tells_the_user_to_wait_a_minute(self):
        code, out, _ = self.run_auth("auth", "password", "reset", "--email", EMAIL, "--send-code")
        self.assertEqual(code, 0, out)
        self.assertIn(WAIT_HINT, out.lower())

    def test_the_message_is_identical_whether_or_not_the_address_exists(self):
        self.idp.add_user("known@example.com")
        messages = []
        for email in ("known@example.com", "stranger@example.com"):
            code, body, _ = self.run_json("auth", "otp", "start", "--email", email)
            self.assertEqual(code, 0, body)
            messages.append(body["message"])
        self.assertEqual(messages[0], messages[1])
        self.assertIn(WAIT_HINT, messages[0].lower())
        resets = []
        for email in ("known@example.com", "stranger@example.com"):
            code, out, _ = self.run_auth("auth", "password", "reset", "--email", email, "--send-code")
            self.assertEqual(code, 0, out)
            resets.append(out)
        self.assertEqual(resets[0], resets[1])
        self.assertIn(WAIT_HINT, resets[0].lower())


class StatusEnvironmentTest(AuthTestCase):
    def test_a_valid_test_seam_reports_the_test_seam_environment(self):
        code, body, _ = self.run_json("auth", "status")
        self.assertEqual(code, 0, body)
        self.assertTrue(body["test_seam"])
        self.assertEqual(body["environment"], "test-seam")

    def test_without_the_seam_the_configured_environment_is_reported(self):
        for name in ("DEVTEAM_AUTH_TEST_URL", "DEVTEAM_AUTH_TEST_KID", "DEVTEAM_AUTH_TEST_PUBKEY"):
            self.addCleanup(os.environ.__setitem__, name, os.environ[name])
            os.environ.pop(name)
        code, out, _ = self.run_inproc(["auth", "status", "--json"])
        body = json.loads(out)
        self.assertFalse(body["test_seam"], body)
        self.assertEqual(body["environment"], "prod")


class DisabledProviderTest(AuthTestCase):
    def setUp(self):
        super().setUp()
        os.environ["DISPLAY"] = ":0"
        self.addCleanup(os.environ.pop, "DISPLAY", None)
        self.opened = []

    def _open(self, url):
        self.opened.append(url)
        return True

    def run_oauth(self, argv, timeout=3):
        with mock.patch.object(oauth, "open_browser", self._open), mock.patch.object(
            oauth, "CALLBACK_TIMEOUT", timeout
        ):
            return self.run_inproc(argv)

    def assert_refused(self, argv, provider):
        self.idp.external[provider] = False
        with mock.patch.object(oauth, "Listener") as listener:
            code, out, _err = self.run_oauth(argv)
        self.assertEqual(code, 3, out)
        body = json.loads(out)
        self.assertEqual(body["details"]["reason"], "provider_disabled")
        self.assertIn("GitHub" if provider == "github" else "Google", body["error"])
        listener.assert_not_called()
        self.assertEqual(self.opened, [])

    def test_login_github_refuses_a_disabled_provider_before_the_browser(self):
        self.assert_refused(["auth", "login", "--github", "--json"], "github")

    def test_login_google_refuses_a_disabled_provider_before_the_browser(self):
        self.assert_refused(["auth", "login", "--google", "--json"], "google")

    def test_profile_link_github_refuses_a_disabled_provider_before_the_browser(self):
        self.sign_in()
        self.assert_refused(["auth", "profile", "link", "--github", "--json"], "github")

    def test_a_failing_settings_call_still_proceeds_to_the_browser(self):
        failures = (
            (500, {"msg": "boom"}),
            (200, "not-json-object"),
            (429, {"msg": "slow down"}),
            (200, {"disable_signup": False}),
        )
        for forced in failures:
            self.opened.clear()
            self.idp.forced["/auth/v1/settings"] = forced
            self.idp.external["github"] = False
            self.run_oauth(["auth", "login", "--github", "--json"], timeout=0.2)
            self.assertEqual(len(self.opened), 1, forced)

    def test_an_enabled_provider_proceeds_to_the_browser(self):
        self.run_oauth(["auth", "login", "--github", "--json"], timeout=0.2)
        self.assertEqual(len(self.opened), 1)


if __name__ == "__main__":
    unittest.main()
