"""The sign-in provider avatar: source choice, the guarded fetch, the machine-local cache.

No test reaches the network. The fetch helper is exercised against a loopback server through its
explicit test parameter; the commands run in process with ``auth_avatar._fetch`` patched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from auth_support import CODE, AuthTestCase  # noqa: E402
from test_auth_oauth import BrowserTestCase  # noqa: E402

from devteam import auth as auth_module  # noqa: E402
from devteam import auth_avatar as avatar  # noqa: E402
from devteam import auth_session  # noqa: E402
from devteam import jsonio, paths  # noqa: E402
from devteam.integrations import http  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40
WEBP = b"RIFF\x24\x00\x00\x00WEBP" + b"w" * 40
GIF = b"GIF89a" + b"g" * 40
GURL = "https://lh3.googleusercontent.com/a/SECRET-PATH-google=s96-c"
GURL2 = "https://lh3.googleusercontent.com/a/SECRET-PATH-google-two=s96-c"
HURL = "https://avatars.githubusercontent.com/u/424242?v=4"


class ImageServer:
    """A loopback server answering the shapes the fetch helper must accept or refuse."""

    def __init__(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # noqa: D102
                pass

            def do_GET(self):  # noqa: N802
                outer.paths.append(self.path)
                outer.headers.append(dict(self.headers))
                route = outer.routes.get(self.path.split("?")[0])
                if route is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                status, ctype, body, extra = route
                self.send_response(status)
                if ctype:
                    self.send_header("Content-Type", ctype)
                for key, value in extra.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.paths = []
        self.headers = []
        self.routes = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base = "http://127.0.0.1:{}".format(self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def add(self, path, ctype, body, status=200, **extra):
        self.routes[path] = (status, ctype, body, extra)


class UrlPolicyTest(unittest.TestCase):
    def check(self, url, loopback=False):
        return http.validate_asset_url(url, avatar.ALLOWED_HOSTS, loopback)

    def test_the_allow_list_is_exact_hosts_and_the_seams_are_at_production_defaults(self):
        self.assertEqual(
            avatar.ALLOWED_HOSTS,
            (
                "lh3.googleusercontent.com",
                "lh4.googleusercontent.com",
                "lh5.googleusercontent.com",
                "lh6.googleusercontent.com",
                "avatars.githubusercontent.com",
            ),
        )
        self.assertIs(avatar._allow_loopback_http, False)
        self.assertEqual(avatar._extra_hosts, ())

    def test_the_allowed_hosts_are_accepted(self):
        self.assertEqual(self.check(GURL), GURL)
        self.assertEqual(self.check(HURL), HURL)
        for number in (3, 4, 5, 6):
            url = "https://lh{}.googleusercontent.com/a/x".format(number)
            self.assertEqual(self.check(url), url)
        self.assertEqual(self.check("https://lh3.googleusercontent.com:443/a/x"), "https://lh3.googleusercontent.com:443/a/x")

    def test_everything_else_is_refused(self):
        for url in (
            "http://lh3.googleusercontent.com/a/x",
            "https://lh3.googleusercontent.com:8443/a/x",
            "https://lh3.googleusercontent.com@evil.example/a/x",
            "https://user:pw@lh3.googleusercontent.com/a/x",
            "https://evil.example/lh3.googleusercontent.com",
            "https://x.lh3.googleusercontent.com/a/x",
            "https://lh3.googleusercontent.com.evil.example/a/x",
            "https://lh7.googleusercontent.com/a/x",
            "https://lh2.googleusercontent.com/a/x",
            "https://lh33.googleusercontent.com/a/x",
            "https://x.lh4.googleusercontent.com/a/x",
            "https://googleusercontent.com/a/x",
            "https://avatars.githubusercontent.com.evil.example/u/1",
            "ftp://avatars.githubusercontent.com/u/1",
            "//avatars.githubusercontent.com/u/1",
            "https://avatars.githubusercontent.com\\@evil.example/u/1",
            " https://avatars.githubusercontent.com/u/1",
            "",
            None,
            42,
        ):
            self.assertIsNone(self.check(url), url)

    def test_loopback_http_is_only_open_with_the_explicit_parameter(self):
        url = "http://127.0.0.1:9/x"
        self.assertIsNone(http.validate_asset_url(url, ("127.0.0.1",), False))
        self.assertEqual(http.validate_asset_url(url, ("127.0.0.1",), True), url)
        self.assertIsNone(http.validate_asset_url("http://example.com/x", ("example.com",), True))


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.server = ImageServer()
        self.addCleanup(self.server.stop)

    def get(self, path, **kwargs):
        return http.get_image(self.server.base + path, ("127.0.0.1",), allow_loopback_http=True, **kwargs)

    def test_png_and_jpeg_are_accepted_and_only_those_are_asked_for(self):
        self.server.add("/a.png", "image/png", PNG)
        self.server.add("/a.jpg", "image/jpeg", JPEG)
        self.assertEqual(self.get("/a.png"), (PNG, "png"))
        self.assertEqual(self.get("/a.jpg"), (JPEG, "jpeg"))
        self.assertEqual(self.server.headers[0]["Accept"], "image/png,image/jpeg")

    def test_webp_and_gif_are_refused_even_with_a_matching_type_and_bytes(self):
        self.server.add("/a.webp", "image/webp", WEBP)
        self.server.add("/a.gif", "image/gif", GIF)
        self.server.add("/b.webp", "image/png", WEBP)
        for path in ("/a.webp", "/a.gif", "/b.webp"):
            with self.assertRaises(http.FetchError, msg=path) as caught:
                self.get(path)
            self.assertEqual(caught.exception.reason, "not_image", path)

    def test_a_caller_can_shorten_the_deadline_but_not_lengthen_it(self):
        self.server.add("/a.png", "image/png", PNG)
        with mock.patch.object(http.time, "monotonic", return_value=1000.0):
            with mock.patch.object(http, "_read_capped", side_effect=lambda r, deadline, limit: (PNG, deadline)[0]) as read:
                self.get("/a.png", total_deadline=3)
                self.get("/a.png", total_deadline=500)
        self.assertEqual([call.args[1] for call in read.call_args_list], [1003.0, 1020.0])

    def test_a_redirect_to_the_same_host_is_followed(self):
        self.server.add("/a.png", "image/png", PNG)
        self.server.add("/go", None, b"", status=302, Location="/a.png?v=4")
        self.assertEqual(self.get("/go")[1], "png")

    def test_a_redirect_to_another_host_is_refused(self):
        other = "http://localhost:{}/a.png".format(self.server.port)
        self.server.add("/a.png", "image/png", PNG)
        self.server.add("/away", None, b"", status=302, Location=other)
        with self.assertRaises(http.FetchError):
            self.get("/away")
        self.assertEqual(self.server.paths, ["/away"])

    def test_the_size_cap_is_enforced(self):
        self.server.add("/big.png", "image/png", PNG + b"x" * (http.IMAGE_MAX_BYTES + 1))
        with self.assertRaises(http.FetchError) as caught:
            self.get("/big.png")
        self.assertEqual(caught.exception.reason, "too_large")
        self.server.add("/exact.png", "image/png", PNG + b"x" * (http.IMAGE_MAX_BYTES - len(PNG)))
        self.assertEqual(self.get("/exact.png")[1], "png")

    def test_svg_html_and_unknown_types_are_refused(self):
        svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
        self.server.add("/a.svg", "image/svg+xml", svg)
        self.server.add("/a.html", "text/html", b"<html></html>")
        self.server.add("/none", None, PNG)
        for path in ("/a.svg", "/a.html", "/none"):
            with self.assertRaises(http.FetchError, msg=path) as caught:
                self.get(path)
            self.assertEqual(caught.exception.reason, "not_image", path)

    def test_a_content_type_that_disagrees_with_the_bytes_is_refused(self):
        self.server.add("/lie.png", "image/png", b"<svg></svg>")
        self.server.add("/lie2.png", "image/png", JPEG)
        self.server.add("/lie3.png", "image/webp", b"RIFF\x00\x00\x00\x00WAVE" + b"x" * 20)
        for path in ("/lie.png", "/lie2.png", "/lie3.png"):
            with self.assertRaises(http.FetchError, msg=path):
                self.get(path)

    def test_an_http_error_is_a_fetch_error(self):
        with self.assertRaises(http.FetchError):
            self.get("/missing.png")

    def test_a_refused_host_never_opens_a_connection(self):
        with self.assertRaises(http.FetchError):
            http.get_image(self.server.base + "/a.png", avatar.ALLOWED_HOSTS, allow_loopback_http=True)
        self.assertEqual(self.server.paths, [])

    def test_the_url_is_not_in_any_error(self):
        secret = "/SECRET-PATH-xyz.png"
        self.server.add(secret, "text/html", b"x")
        with self.assertRaises(http.FetchError) as caught:
            self.get(secret)
        self.assertNotIn("SECRET-PATH", str(caught.exception) + repr(caught.exception.summary))


def user_with(*identities, metadata=None):
    return {
        "id": "7b0e6c58-0b0e-4c0a-9d5b-2f0f8f6e1a11",
        "user_metadata": metadata or {},
        "identities": [
            {"identity_id": "i{}".format(n), "provider": provider, "identity_data": data}
            for n, (provider, data) in enumerate(identities)
        ],
    }


class ChoiceTest(unittest.TestCase):
    def test_avatar_url_wins_over_picture(self):
        user = user_with(("google", {"avatar_url": GURL, "picture": GURL2}))
        self.assertEqual(avatar.choose(user, "google"), ("google", GURL))

    def test_picture_is_the_fallback_key(self):
        self.assertEqual(avatar.choose(user_with(("google", {"picture": GURL2})), "google"), ("google", GURL2))

    def test_user_metadata_is_never_a_source(self):
        user = user_with(("google", {"email": "a@b.c"}), metadata={"avatar_url": GURL, "picture": GURL})
        self.assertIsNone(avatar.choose(user, "google"))

    def test_other_providers_and_bad_urls_are_ignored(self):
        user = user_with(
            ("email", {"avatar_url": GURL}),
            ("google", {"avatar_url": "https://evil.example/x.png", "picture": "http://lh3.googleusercontent.com/a"}),
            ("github", {"avatar_url": 5}),
        )
        self.assertEqual(avatar.candidates(user), [])

    def test_the_signup_provider_is_preferred(self):
        user = user_with(("google", {"avatar_url": GURL}), ("github", {"avatar_url": HURL}))
        self.assertEqual(avatar.choose(user, "github"), ("github", HURL))
        self.assertEqual(avatar.choose(user, "google"), ("google", GURL))

    def test_an_email_signup_takes_the_first_linked_identity_with_an_image(self):
        user = user_with(("email", {}), ("github", {"avatar_url": HURL}), ("google", {"avatar_url": GURL}))
        self.assertEqual(avatar.choose(user, "email"), ("github", HURL))

    def test_no_image_means_initials(self):
        self.assertIsNone(avatar.choose(user_with(("email", {})), "email"))
        self.assertIsNone(avatar.choose({}, "email"))
        self.assertIsNone(avatar.choose(None, "email"))

    def test_an_unlinked_signup_provider_falls_back(self):
        user = user_with(("email", {}), ("github", {"avatar_url": HURL}))
        self.assertEqual(avatar.choose(user, "google"), ("github", HURL))


class AvatarCommandTest(AuthTestCase):
    GEMAIL = "gina@example.com"

    def setUp(self):
        super().setUp()
        self.fetches = []
        self.fetch_result = [PNG]
        self._original_fetch = avatar._fetch
        patcher = mock.patch.object(avatar, "_fetch", self.fake_fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_fetch(self, url):
        self.fetches.append(url)
        result = self.fetch_result[0]
        if isinstance(result, Exception):
            raise result
        return result, "png"

    def google_user(self, **extra):
        data = {"avatar_url": GURL}
        data.update(extra)
        return self.idp.add_user(self.GEMAIL, provider="google", identity_extra=data)

    def sign_in_inproc(self, email):
        self.assertEqual(self.run_inproc(["auth", "otp", "start", "--email", email, "--json"])[0], 0)
        code, out, _ = self.run_inproc(["auth", "otp", "verify", "--email", email, "--json"], CODE + "\n")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def run_inproc_json(self, *args):
        code, out, err = self.run_inproc(list(args) + ["--json"])
        body = json.loads(out)
        if isinstance(body, dict) and body.get("ok") is True and "source" in body:
            body = {key: value for key, value in body.items() if key != "ok"}
        return code, body, err

    def cache_dir(self, account_id):
        return paths.known_machine_dir() / ".avatar-cache" / account_id

    # -- fetch timing ------------------------------------------------------------

    def test_sign_in_fetches_and_caches_the_image(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(self.fetches, [GURL])
        directory = self.cache_dir(user["id"])
        self.assertEqual((directory / "provider.img").read_bytes(), PNG)
        state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["source"], "google")
        self.assertEqual(set(state), {"schema", "source", "url_hash", "fetched_at", "size", "sha256", "attempt"})
        self.assertEqual((state["size"], state["sha256"]), (len(PNG), hashlib.sha256(PNG).hexdigest()))
        self.assertEqual(state["attempt"]["ok"], True)
        self.assertNotIn("SECRET-PATH", json.dumps(state))

    def test_profile_show_reuses_a_fresh_cache(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        code, body, _ = self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.fetches), 1)
        self.assertEqual(body["account"]["avatar"]["source"], "google")
        self.assertRegex(body["account"]["avatar"]["updated_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_a_cache_older_than_seven_days_is_refetched(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        state["fetched_at"] -= 7 * 24 * 3600 + 5
        jsonio.write_json_atomic(state_file, state)
        self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(len(self.fetches), 2)
        self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(len(self.fetches), 2)

    def test_a_changed_url_is_refetched(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        user["identities"][0]["identity_extra"]["avatar_url"] = GURL2
        self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(self.fetches, [GURL, GURL2])

    def test_check_and_status_never_fetch(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        shutil.rmtree(str(self.cache_dir(user["id"])))
        self.fetches.clear()
        for command in (["auth", "status"], ["auth", "status", "--offline"], ["auth", "check"], ["auth", "check", "--offline"]):
            self.run_inproc_json(*command)
        self.assertEqual(self.fetches, [])
        self.assertFalse(self.cache_dir(user["id"]).exists())

    # -- failure -----------------------------------------------------------------

    def test_a_failed_fetch_with_no_cache_is_initials_and_the_command_succeeds(self):
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        code, body, _ = self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(code, 0)
        self.assertEqual(body["account"]["avatar"], {"source": "initials", "updated_at": None})
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((code, body["source"], body["path"]), (0, "initials", None))

    def test_a_failed_refresh_keeps_the_stale_cache(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        state["fetched_at"] -= 30 * 24 * 3600
        jsonio.write_json_atomic(state_file, state)
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(code, 0)
        self.assertEqual(body["source"], "google")
        self.assertEqual(Path(body["path"]).read_bytes(), PNG)

    def test_an_unexpected_filesystem_error_does_not_fail_the_command(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        shutil.rmtree(str(paths.known_machine_dir() / ".avatar-cache"))
        with mock.patch.object(avatar, "_write", side_effect=OSError("disk full")):
            code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((code, body["source"]), (0, "initials"))
        self.fetch_result[0] = OSError("boom")
        self.assertEqual(self.run_inproc_json("auth", "profile", "show")[0], 0)

    # -- choice through the commands ---------------------------------------------

    def test_an_email_account_that_links_github_gets_its_image(self):
        self.idp.add_user(EMAIL_ADA)
        self.sign_in_inproc(EMAIL_ADA)
        self.assertEqual(self.fetches, [])
        user = self.idp.users[EMAIL_ADA]
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e51", "provider": "github", "email": EMAIL_ADA, "identity_extra": {"avatar_url": HURL}}
        )
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((code, body["source"]), (0, "github"))
        self.assertEqual(self.fetches, [HURL])

    def test_unlinking_falls_back_to_the_other_identity_then_to_initials(self):
        user = self.google_user()
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e51", "provider": "github", "email": self.GEMAIL, "identity_extra": {"avatar_url": HURL}}
        )
        user["identities"].append({"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e52", "provider": "email", "email": self.GEMAIL})
        self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(self.run_inproc_json("auth", "profile", "avatar", "show")[1]["source"], "google")
        self.assertEqual(self.run_inproc_json("auth", "profile", "unlink", "--google")[0], 0)
        self.assertEqual(self.run_inproc_json("auth", "profile", "avatar", "show")[1]["source"], "github")
        code, body, err = self.run_inproc_json("auth", "profile", "unlink", "--github")
        self.assertEqual(code, 0, (body, err))
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((body["source"], body["path"]), ("initials", None))
        self.assertFalse(self.cache_dir(user["id"]).exists())

    def test_user_metadata_never_feeds_the_fetch(self):
        user = self.idp.add_user(self.GEMAIL, provider="google")
        user["metadata_extra"] = {"avatar_url": GURL, "picture": GURL}
        self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(self.fetches, [])
        self.assertEqual(self.run_inproc_json("auth", "profile", "show")[1]["account"]["avatar"]["source"], "initials")

    # -- cleanup -----------------------------------------------------------------

    def test_sign_out_removes_the_account_cache(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.assertTrue(self.cache_dir(user["id"]).is_dir())
        self.assertEqual(self.run_inproc_json("auth", "logout")[0], 0)
        self.assertFalse(self.cache_dir(user["id"]).exists())

    def test_deleting_the_account_removes_the_cache(self):
        user = self.google_user()
        user["identities"].append({"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e52", "provider": "email", "email": self.GEMAIL})
        self.sign_in_inproc(self.GEMAIL)
        self.assertTrue(self.cache_dir(user["id"]).is_dir())
        self.run_inproc(["auth", "delete", "--send-code", "--json"])
        code, _out, _err = self.run_inproc(["auth", "delete", "--yes", "--json"], CODE + "\n")
        self.assertEqual(code, 0)
        self.assertFalse(self.cache_dir(user["id"]).exists())

    def test_sign_out_removes_every_accounts_cache_and_the_directory(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        other = self.cache_dir("11111111-2222-4333-8444-555555555555")
        other.mkdir(parents=True)
        (other / "provider.img").write_bytes(PNG)
        (other.parent / "stray.txt").write_text("x")
        self.run_inproc_json("auth", "logout")
        self.assertFalse(other.parent.exists())

    def test_switching_to_another_account_removes_the_previous_accounts_cache(self):
        first = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.assertTrue(self.cache_dir(first["id"]).is_dir())
        self.idp.add_user(EMAIL_ADA)
        self.sign_in_inproc(EMAIL_ADA)
        self.assertFalse(self.cache_dir(first["id"]).exists())

    def test_a_session_that_expires_server_side_removes_the_cache(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.assertTrue(self.cache_dir(user["id"]).is_dir())
        path = next(Path(self.home).rglob("entitlement.json"))
        record = json.loads(path.read_text())
        record.update(skew=9 * 86400)
        path.write_text(json.dumps(record))
        for item in self.idp.sessions.values():
            item["alive"] = False
        auth_session._forget_memory()
        code, body, _ = self.run_inproc_json("auth", "check")
        self.assertEqual((code, body["entitlement"]["status"]), (1, "signed_out"))
        self.assertFalse(self.cache_dir(user["id"]).exists())

    def test_a_fetch_that_outlives_the_sign_out_writes_nothing(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        state["fetched_at"] -= 30 * 24 * 3600
        jsonio.write_json_atomic(state_file, state)
        original = self.fake_fetch

        def sign_out_first(url):
            auth_session.clear_local()
            return original(url)

        with mock.patch.object(avatar, "_fetch", sign_out_first):
            code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(code, 0)
        self.assertFalse(self.cache_dir(user["id"]).parent.exists())

    def test_refresh_without_a_session_for_the_account_writes_nothing(self):
        user = self.google_user()
        paths.machine_dir().mkdir(parents=True, exist_ok=True)
        view = avatar.refresh(self.idp.user_json(user), "google")
        self.assertEqual(view["source"], "initials")
        self.assertFalse(self.cache_dir(user["id"]).exists())

    def test_a_symlinked_cache_root_is_not_followed(self):
        user = self.google_user()
        target = Path(self.home) / "elsewhere"
        target.mkdir()
        paths.machine_dir().mkdir(parents=True, exist_ok=True)
        root = paths.machine_dir() / ".avatar-cache"
        os.symlink(str(target), str(root))
        self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(self.fetches, [])
        self.assertEqual(self.run_inproc_json("auth", "profile", "avatar", "show")[1]["source"], "initials")
        avatar.forget(user["id"])
        self.assertTrue(target.is_dir())

    def test_a_non_uuid_account_id_gets_no_cache(self):
        self.assertEqual(avatar.refresh(user_with(("google", {"avatar_url": GURL})), "google", account_id="../../x")["source"], "initials")
        self.assertEqual(avatar.cached("../../x")["source"], "initials")

    # -- output shapes ------------------------------------------------------------

    def test_json_shapes_and_the_path(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(code, 0)
        self.assertEqual(set(body), {"source", "path", "updated_at", "root"})
        path = Path(body["path"])
        self.assertTrue(path.is_absolute() and path.is_file())
        root = Path(body["root"])
        self.assertTrue(root.is_absolute() and root.name == ".avatar-cache" and root.is_dir())
        self.assertEqual(path, root / user["id"] / "provider.img")
        self.assertEqual(path, self.cache_dir(user["id"]) / "provider.img")
        code, body, _ = self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(set(body["account"]["avatar"]), {"source", "updated_at"})
        self.assertEqual(self.run_inproc_json("auth", "profile", "avatar")[1]["source"], "google")

    def test_email_only_account_reports_initials_in_both_commands(self):
        self.idp.add_user(EMAIL_ADA)
        self.sign_in_inproc(EMAIL_ADA)
        self.assertEqual(self.run_inproc_json("auth", "profile", "show")[1]["account"]["avatar"], {"source": "initials", "updated_at": None})
        body = self.run_inproc_json("auth", "profile", "avatar", "show")[1]
        self.assertEqual((body["source"], body["path"], body["updated_at"]), ("initials", None, None))
        self.assertEqual(self.fetches, [])

    def test_the_image_url_is_in_no_output_and_no_stored_file(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.run_inproc_json("auth", "profile", "show")
        self.run_inproc_json("auth", "profile", "avatar", "show")
        self.run_inproc_json("auth", "profile", "identities")
        code, out, err = self.run_inproc(["auth", "profile", "show"])
        self.assertEqual(code, 0)
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        self.run_inproc(["auth", "profile", "avatar", "show"])
        for text in self.outputs + [out, err]:
            self.assertNotIn("SECRET-PATH", text)
            self.assertNotIn("googleusercontent", text)
        for name, raw in self.store_files().items():
            self.assertNotIn(b"SECRET-PATH", raw, name)
            self.assertNotIn(b"googleusercontent", raw, name)

    # -- offline, backoff, ordering, integrity -------------------------------------

    def go_offline(self):
        self.idp.down = True
        auth_session._forget_memory()

    def test_offline_with_a_cache_answers_from_the_cache(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.go_offline()
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((code, body["source"]), (0, "google"))
        self.assertEqual(body["path"], str(self.cache_dir(user["id"]) / "provider.img"))
        self.assertTrue(Path(body["path"]).is_file())
        code, body, _ = self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(code, 0)
        self.assertEqual(body["account"]["avatar"]["source"], "google")
        self.assertEqual(body["account"]["id"], user["id"])
        self.assertTrue(body["account"]["offline"])
        self.assertEqual(len(self.fetches), 1)

    def test_the_offline_marker_is_absent_online_and_present_in_human_output_offline(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        body = self.run_inproc_json("auth", "profile", "show")[1]
        self.assertNotIn("offline", body["account"])
        self.assertNotIn("(offline", self.run_inproc(["auth", "profile", "show"])[1])
        self.assertNotIn("(offline", self.run_inproc(["auth", "profile", "avatar", "show"])[1])
        self.go_offline()
        self.assertIn("(offline: partial)", self.run_inproc(["auth", "profile", "show"])[1])
        self.assertIn("(offline)", self.run_inproc(["auth", "profile", "avatar", "show"])[1])

    def test_offline_without_a_cache_is_initials(self):
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        self.go_offline()
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((code, body["source"], body["path"]), (0, "initials", None))
        self.assertEqual(self.run_inproc_json("auth", "profile", "show")[0], 0)

    def test_an_expired_session_is_still_an_error_for_the_avatar_command(self):
        self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        for item in self.idp.sessions.values():
            item["alive"] = False
        auth_session._forget_memory()
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual(code, 1, body)

    def test_a_failed_fetch_is_not_retried_for_ten_minutes(self):
        user = self.google_user()
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(len(self.fetches), 1)
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        self.assertEqual((state["source"], state["attempt"]["ok"]), (None, False))
        for _ in range(3):
            self.run_inproc_json("auth", "profile", "avatar", "show")
            self.run_inproc_json("auth", "profile", "show")
        self.assertEqual(len(self.fetches), 1, "a failed fetch was retried inside the backoff window")
        state["attempt"]["at"] -= 11 * 60
        jsonio.write_json_atomic(state_file, state)
        self.fetch_result[0] = PNG
        code, body, _ = self.run_inproc_json("auth", "profile", "avatar", "show")
        self.assertEqual((len(self.fetches), body["source"]), (2, "google"))

    def test_a_failed_refresh_backs_off_but_keeps_serving_the_stale_image(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        state["fetched_at"] -= 30 * 24 * 3600
        jsonio.write_json_atomic(state_file, state)
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        for _ in range(3):
            body = self.run_inproc_json("auth", "profile", "avatar", "show")[1]
            self.assertEqual(body["source"], "google")
        self.assertEqual(len(self.fetches), 2)
        self.assertEqual(jsonio.read_json(state_file)["attempt"]["ok"], False)

    def test_sign_in_fetches_the_avatar_after_the_license(self):
        self.google_user()
        seen = []
        original = self.fake_fetch

        def record(url):
            seen.append(self.idp.entitlement_calls)
            return original(url)

        with mock.patch.object(avatar, "_fetch", record):
            self.sign_in_inproc(self.GEMAIL)
        self.assertEqual(seen, [1])

    def test_the_fetch_uses_a_short_deadline(self):
        self.assertEqual(avatar.FETCH_TIMEOUT, 3)
        fetched = {}

        def spy(url, hosts, **kwargs):
            fetched.update(kwargs)
            return PNG, "png"

        with mock.patch.object(avatar, "_fetch", self._original_fetch), mock.patch.object(http, "get_image", spy):
            avatar._fetch(GURL)
        self.assertEqual((fetched["timeout"], fetched["total_deadline"]), (3, 3))

    def test_unlinking_does_not_ask_the_server_for_the_user_again(self):
        user = self.google_user()
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e51", "provider": "github", "email": self.GEMAIL, "identity_extra": {"avatar_url": HURL}}
        )
        self.sign_in_inproc(self.GEMAIL)
        def user_reads():
            return [c for c in self.idp.calls_to("/auth/v1/user") if c["path"] == "/auth/v1/user" and c["method"] == "GET"]

        before = len(user_reads())
        self.assertEqual(self.run_inproc_json("auth", "profile", "unlink", "--google")[0], 0)
        self.assertEqual(len(user_reads()) - before, 1)
        self.assertEqual(self.fetches[-1], HURL)

    def test_a_symlinked_image_is_no_cache_and_is_never_written_through(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        image = self.cache_dir(user["id"]) / "provider.img"
        target = Path(self.home) / "victim.bin"
        target.write_bytes(PNG)
        image.unlink()
        os.symlink(str(target), str(image))
        self.assertEqual(avatar.cached(user["id"])["path"], None)
        self.fetch_result[0] = http.FetchError("unreachable", "Cannot reach the server")
        self.assertEqual(self.run_inproc_json("auth", "profile", "avatar", "show")[1]["source"], "initials")
        state_file = self.cache_dir(user["id"]) / "state.json"
        state = jsonio.read_json(state_file)
        state["attempt"]["at"] -= 3600
        jsonio.write_json_atomic(state_file, state)
        self.fetch_result[0] = PNG + b"new"
        body = self.run_inproc_json("auth", "profile", "avatar", "show")[1]
        self.assertEqual(body["source"], "google")
        self.assertFalse(image.is_symlink())
        self.assertEqual(target.read_bytes(), PNG)

    def test_an_image_that_disagrees_with_its_state_is_no_cache(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        image = self.cache_dir(user["id"]) / "provider.img"
        self.assertEqual(avatar.cached(user["id"])["source"], "google")
        image.write_bytes(b"X" * len(PNG))
        self.assertEqual(avatar.cached(user["id"])["source"], "initials")
        image.write_bytes(PNG + b"extra")
        self.assertEqual(avatar.cached(user["id"])["source"], "initials")
        image.write_bytes(PNG)
        self.assertEqual(avatar.cached(user["id"])["source"], "google")
        image.unlink()
        self.assertEqual(avatar.cached(user["id"])["path"], None)

    def test_a_tampered_cache_is_refetched(self):
        user = self.google_user()
        self.sign_in_inproc(self.GEMAIL)
        (self.cache_dir(user["id"]) / "provider.img").write_bytes(b"X" * len(PNG))
        body = self.run_inproc_json("auth", "profile", "avatar", "show")[1]
        self.assertEqual((body["source"], len(self.fetches)), ("google", 2))
        self.assertEqual(Path(body["path"]).read_bytes(), PNG)

    def test_the_root_is_reported_even_without_an_image(self):
        self.idp.add_user(EMAIL_ADA)
        self.sign_in_inproc(EMAIL_ADA)
        body = self.run_inproc_json("auth", "profile", "avatar", "show")[1]
        self.assertEqual((body["path"], body["source"]), (None, "initials"))
        self.assertEqual(body["root"], str(paths.known_machine_dir() / ".avatar-cache"))

    def test_the_signup_method_resolution_order(self):
        resolve = auth_module._signup_method
        user = {"app_metadata": {"provider": "email"}}
        meta = {"provider": "github"}
        self.assertEqual(resolve(user, {"signup_method": "google"}, meta), "google")
        self.assertEqual(resolve(user, {}, meta), "email")
        self.assertEqual(resolve(user, None, meta), "email")
        self.assertEqual(resolve({}, None, meta), "github")
        self.assertEqual(resolve({"app_metadata": {"provider": ""}}, {"signup_method": ""}, meta), "github")
        self.assertIsNone(resolve({}, None, None))


class SignupMethodTest(BrowserTestCase):
    """The choice must not flip between a login and `profile show`, whichever provider logged in."""

    def setUp(self):
        super().setUp()
        self.fetches = []

        def fake_fetch(url):
            self.fetches.append(url)
            return PNG, "png"

        patcher = mock.patch.object(avatar, "_fetch", fake_fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_email_account_logging_in_with_the_second_identity_keeps_the_same_choice(self):
        email = self.idp.oauth_emails["github"]
        user = self.idp.add_user(email)
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e61", "provider": "google", "email": email, "identity_extra": {"avatar_url": GURL}}
        )
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e62", "provider": "github", "email": email, "identity_extra": {"avatar_url": HURL}}
        )
        code, out, _ = self.login("github")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.fetches, [GURL], "the login provider was used instead of the first linked image")
        code, out, _ = self.run_inproc(["auth", "profile", "avatar", "show", "--json"])
        self.assertEqual((code, json.loads(out)["source"]), (0, "google"))
        code, out, _ = self.run_inproc(["auth", "profile", "show", "--json"])
        self.assertEqual(json.loads(out)["account"]["avatar"]["source"], "google")
        self.assertEqual(self.fetches, [GURL])

    def test_a_github_signup_keeps_github_when_google_logs_in(self):
        email = self.idp.oauth_emails["google"]
        user = self.idp.add_user(email, provider="github", identity_extra={"avatar_url": HURL})
        user["identities"].append(
            {"identity_id": "6a1d7a52-3b0a-4f55-8f0e-0a1b2c3d4e63", "provider": "google", "email": email, "identity_extra": {"avatar_url": GURL}}
        )
        code, out, _ = self.login("google")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.fetches, [HURL])
        code, out, _ = self.run_inproc(["auth", "profile", "show", "--json"])
        self.assertEqual(json.loads(out)["account"]["avatar"]["source"], "github")


EMAIL_ADA = "ada@example.com"


if __name__ == "__main__":
    unittest.main()
