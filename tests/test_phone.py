"""
Tests for the phone chat page, the token protection and the launcher script.
No real APIs, phone or server are used.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app.main as api
from brain.ai_engine import Reply

try:
    from fastapi.testclient import TestClient
except Exception:  # the test client needs an extra package
    TestClient = None

PROJECT = Path(__file__).resolve().parent.parent
TOKEN = "t" * 32


class FakeAssistant:
    def __init__(self):
        self.screen_flags = []

    def handle(self, message, screen=False):
        self.screen_flags.append(screen)
        reply = Reply(f"ANSWER:{message}\nhttps://example.com/a")
        reply.spoken = "short version"
        if message.startswith("draw"):
            reply.svg = "<svg xmlns='http://www.w3.org/2000/svg'></svg>"
        return reply


@unittest.skipIf(TestClient is None, "fastapi test client unavailable")
class TokenTests(unittest.TestCase):

    def setUp(self):
        patches = [
            mock.patch.dict(os.environ, {"SAM_API_TOKEN": TOKEN}),
            mock.patch.object(api.app.state, "assistant", FakeAssistant(),
                              create=True),
            mock.patch("app.main.time.sleep"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        # Not used as a context manager, so the real engine never starts.
        self.client = TestClient(api.app)

    def chat(self, token=TOKEN, message="hello"):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.post("/chat", json={"message": message},
                                headers=headers)

    def test_right_token_gets_the_answer_and_the_spoken_version(self):
        response = self.chat()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"],
                         "ANSWER:hello\nhttps://example.com/a")
        self.assertEqual(response.json()["spoken"], "short version")

    def test_chat_asks_for_screen_style_answers_and_returns_sketches(self):
        assistant = FakeAssistant()
        with mock.patch.object(api.app.state, "assistant", assistant):
            plain = self.chat(message="hello").json()
            drawn = self.chat(message="draw a cat").json()
        self.assertEqual(assistant.screen_flags, [True, True])
        self.assertIsNone(plain["svg"])
        self.assertTrue(drawn["svg"].startswith("<svg"))

    def test_wrong_missing_or_malformed_token_is_refused(self):
        self.assertEqual(self.chat(token="wrong" * 8).status_code, 401)
        self.assertEqual(self.chat(token=None).status_code, 401)
        response = self.client.post(
            "/chat", json={"message": "hi"}, headers={"Authorization": TOKEN})
        self.assertEqual(response.status_code, 401)

    def test_chat_is_switched_off_without_a_long_enough_token(self):
        for value in ("", "short"):
            with mock.patch.dict(os.environ, {"SAM_API_TOKEN": value}):
                self.assertEqual(self.chat().status_code, 503)

    def test_plain_replies_have_no_spoken_version(self):
        plain = mock.Mock()
        plain.handle.return_value = "Just text."
        with mock.patch.object(api.app.state, "assistant", plain):
            self.assertIsNone(self.chat().json()["spoken"])

    def test_health_and_page_need_no_token(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        page = self.client.get("/app")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        self.assertEqual(page.headers["cache-control"], "no-cache")
        self.assertNotIn(TOKEN, page.text)


class PageSafetyTests(unittest.TestCase):

    def setUp(self):
        web = PROJECT / "app" / "web"
        self.html = (web / "index.html").read_text()
        self.js = (web / "app.js").read_text()
        self.everything = self.html + self.js

    def test_page_never_builds_html_from_text(self):
        for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                      "document.write", "eval(", "new Function"):
            self.assertNotIn(risky, self.everything)

    def test_page_loads_nothing_from_other_sites(self):
        self.assertNotRegex(self.everything, r'(src|href)="https?://')
        self.assertNotRegex(self.html, r'<script[^>]*src="https?://')
        self.assertNotIn("importScripts", self.everything)

    def test_page_works_under_a_strict_content_security_policy(self):
        # No inline scripts, styles or event handlers: only /app.js runs.
        self.assertEqual(re.findall(r"<script[^>]*>(.*?)</script>", self.html, re.S), [""])
        self.assertNotRegex(self.html, r"\sstyle=")
        self.assertNotRegex(self.html, r"\son[a-z]+=")
        self.assertIn("img-src 'self' data:", __import__("app.security", fromlist=["x"]).CONTENT_SECURITY_POLICY)

    def test_page_shows_sketches_as_images_not_inline_markup(self):
        self.assertIn("data:image/svg+xml", self.js)
        self.assertIn('document.createElement("img")', self.js)

    def test_page_sends_the_token_as_a_bearer_header(self):
        self.assertIn('"Authorization": "Bearer " + token', self.js)


class LauncherTests(unittest.TestCase):
    """Runs app/phone.sh in a temporary copy, with a stand-in Python."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "app").mkdir()
        script = (PROJECT / "app" / "phone.sh").read_text()
        (self.root / "app" / "phone.sh").write_text(script)

        fake = self.root / "fakepython"
        fake.write_text(
            '#!/bin/bash\n'
            'if [ "$1" = "-c" ]; then exec python3 "$@"; fi\n'
            'echo "SERVER STARTED: $@"\n'
        )
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.env = {**os.environ, "SAM_PYTHON": str(fake)}

    def run_script(self, *args):
        return subprocess.run(
            ["bash", str(self.root / "app" / "phone.sh"), *args],
            capture_output=True, text=True, env=self.env,
        )

    def env_lines(self):
        return (self.root / ".env").read_text().splitlines()

    def test_first_run_creates_a_long_private_token_and_starts_the_server(self):
        result = self.run_script()
        token = [line for line in self.env_lines()
                 if line.startswith("SAM_API_TOKEN=")][0].split("=", 1)[1]
        self.assertGreaterEqual(len(token), 32)
        self.assertIn(token, result.stdout)
        self.assertEqual(stat.S_IMODE((self.root / ".env").stat().st_mode),
                         0o600)
        self.assertIn("--host 127.0.0.1", result.stdout)
        self.assertIn("app.main:app", result.stdout)

    def test_existing_settings_survive_and_are_never_printed(self):
        (self.root / ".env").write_text("GROQ_API_KEY=secret-value-1\nOTHER=2")
        result = self.run_script()
        self.assertIn("GROQ_API_KEY=secret-value-1", self.env_lines())
        self.assertIn("OTHER=2", self.env_lines())
        self.assertNotIn("secret-value-1", result.stdout + result.stderr)

    def test_second_run_keeps_the_same_token(self):
        self.run_script()
        before = self.env_lines()
        result = self.run_script()
        self.assertEqual(self.env_lines(), before)
        self.assertNotIn("Created your phone access token", result.stdout)

    def test_short_or_empty_token_lines_are_replaced_not_duplicated(self):
        (self.root / ".env").write_text("SAM_API_TOKEN=\nSAM_API_TOKEN=abc\nX=1\n")
        self.run_script()
        tokens = [l for l in self.env_lines() if l.startswith("SAM_API_TOKEN=")]
        self.assertEqual(len(tokens), 1)
        self.assertGreaterEqual(len(tokens[0]), 40)
        self.assertIn("X=1", self.env_lines())

    def test_show_token_prints_only_the_token(self):
        self.run_script()
        stored = [l for l in self.env_lines()
                  if l.startswith("SAM_API_TOKEN=")][0].split("=", 1)[1]
        shown = self.run_script("--show-token").stdout.strip()
        self.assertEqual(shown, stored)


if __name__ == "__main__":
    unittest.main()
