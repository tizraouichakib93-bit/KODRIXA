import importlib.util
import pathlib
import unittest
import tempfile
import os
import http.client
import json
import threading
import uuid


os.environ.setdefault("KODRIXA_DB_PATH", str(pathlib.Path(tempfile.gettempdir()) / "kodrixa-ci-auth.sqlite3"))

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("kodrixa_server", ROOT / "backend" / "server.py")
server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(server)


class PayloadValidationTests(unittest.TestCase):
    def test_valid_generation_request(self):
        server.validate_payload("generate", {
            "description": "Create a counter with input validation",
            "language": "python",
        })

    def test_missing_required_field_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing or invalid field"):
            server.validate_payload("generate", {"description": "Create a counter"})

    def test_unsupported_language_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            server.validate_payload("debug", {"code": "print(1)", "language": "unknown"})

    def test_oversized_source_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "too long"):
            server.validate_payload("explain", {"code": "x" * 30001, "language": "python"})

    def test_same_language_translation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "different"):
            server.validate_payload("translate", {
                "source": "print(1)", "from": "python", "to": "python"
            })




class LanguagePromptTests(unittest.TestCase):
    def test_exactly_thirty_languages_are_allowlisted(self):
        self.assertEqual(len(server.SUPPORTED_LANGUAGES), 30)
        self.assertEqual(len(server.LANGUAGE_GUIDANCE), 30)

    def test_new_live_languages_pass_input_validation(self):
        new_languages = {
            "dart", "scala", "r", "lua", "perl", "bash", "powershell", "elixir",
            "haskell", "julia", "matlab", "objectivec", "fsharp", "vbnet", "groovy"
        }
        self.assertTrue(new_languages.issubset(server.SUPPORTED_LANGUAGES))
        for language in sorted(new_languages):
            with self.subTest(language=language):
                server.validate_payload("generate", {"description": "Print a greeting", "language": language})
                server.validate_payload("debug", {"code": "print(1)", "language": language})

    def test_new_language_translation_prompt_has_both_conventions(self):
        prompt = server.build_system_prompt("translate", {"from": "bash", "to": "powershell"})
        self.assertIn("SOURCE LANGUAGE (bash)", prompt)
        self.assertIn("TARGET LANGUAGE (powershell)", prompt)
        self.assertIn("quote variable expansions", prompt)
        self.assertIn("PowerShell 7", prompt)

    def test_all_supported_languages_have_specific_guidance(self):
        self.assertEqual(set(server.SUPPORTED_LANGUAGES), set(server.LANGUAGE_GUIDANCE))
        for language in sorted(server.SUPPORTED_LANGUAGES):
            with self.subTest(language=language):
                prompt = server.build_system_prompt("generate", {"language": language})
                self.assertIn("LANGUAGE-SPECIFIC REQUIREMENTS (" + language + ")", prompt)
                self.assertIn(server.LANGUAGE_GUIDANCE[language], prompt)

    def test_translation_prompt_covers_both_language_directions(self):
        prompt = server.build_system_prompt(
            "translate", {"from": "python", "to": "rust"}
        )
        self.assertIn("SOURCE LANGUAGE (python)", prompt)
        self.assertIn("TARGET LANGUAGE (rust)", prompt)
        self.assertIn("ownership/borrowing", prompt)
        self.assertIn("Translate the entire supplied program", prompt)


class ProviderOutputValidationTests(unittest.TestCase):
    def test_generation_output_is_normalized(self):
        self.assertEqual(
            server.normalize("generate", {"code": "count = 1"}),
            {"code": "count = 1", "notes": []},
        )

    def test_empty_generated_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "empty code"):
            server.normalize("generate", {"code": "  "})

    def test_notes_must_be_a_bounded_list(self):
        with self.assertRaisesRegex(ValueError, "invalid notes"):
            server.normalize("generate", {"code": "print('ok')", "notes": "not a list"})

    def test_oversized_provider_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "oversized code"):
            server.normalize("generate", {"code": "x" * 100001})

    def test_debug_issue_shape_and_line_are_validated(self):
        with self.assertRaisesRegex(ValueError, "invalid issue"):
            server.normalize("debug", {"issues": ["bad issue"], "fixedCode": "print(1)"})

    def test_empty_translation_requires_a_limitation_report(self):
        self.assertEqual(
            server.normalize("translate", {"code": "", "limitations": ["Cannot preserve this runtime feature."]})["code"],
            "",
        )
        with self.assertRaisesRegex(ValueError, "no translation and no limitation"):
            server.normalize("translate", {"code": "", "limitations": []})

    def test_explanation_must_cover_each_non_empty_source_line(self):
        source = "x = 1\nprint(x)"
        result = {
            "items": [
                {"line": 1, "code": "x = 1", "text": "Assigns one to x.", "tag": "Variable"},
                {"line": 2, "code": "print(x)", "text": "Prints x.", "tag": "Output"},
            ],
            "summary": "Assign and print a value.",
        }
        self.assertEqual(len(server.normalize("explain", result, source)["items"]), 2)
        result["items"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            server.normalize("explain", result, source)

    def test_explanation_cannot_claim_the_wrong_source_line(self):
        source = "x = 1"
        result = {
            "items": [{"line": 1, "code": "x = 2", "text": "Assigns a value.", "tag": "Variable"}],
            "summary": "An assignment.",
        }
        with self.assertRaisesRegex(ValueError, "mismatched"):
            server.normalize("explain", result, source)

    def test_debugger_cannot_return_out_of_range_line_numbers(self):
        with self.assertRaisesRegex(ValueError, "out-of-range"):
            server.normalize(
                "debug",
                {"issues": [{"line": 3, "severity": "error", "title": "Issue", "detail": "Bad line."}],
                 "fixedCode": "print(1)"},
                "print(1)\n",
            )


    def test_model_line_numbers_must_be_json_integers(self):
        for invalid in (1.5, "2", True, -1):
            with self.subTest(value=invalid):
                with self.assertRaisesRegex(ValueError, "invalid line number"):
                    server._model_line(invalid)
        self.assertEqual(server._model_line(2), 2)


class OriginSecurityTests(unittest.TestCase):
    def setUp(self):
        self.previous = os.environ.get("KODRIXA_ALLOWED_HOSTS")
        os.environ["KODRIXA_ALLOWED_HOSTS"] = "127.0.0.1,localhost"

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("KODRIXA_ALLOWED_HOSTS", None)
        else:
            os.environ["KODRIXA_ALLOWED_HOSTS"] = self.previous

    @staticmethod
    def check(origin, host):
        handler = object.__new__(server.Handler)
        handler.headers = {"Host": host}
        if origin is not None:
            handler.headers["Origin"] = origin
        return handler._same_origin()

    def test_matching_trusted_origin_is_accepted(self):
        self.assertTrue(self.check("http://127.0.0.1:8000", "127.0.0.1:8000"))

    def test_missing_origin_is_rejected(self):
        self.assertFalse(self.check(None, "127.0.0.1:8000"))

    def test_cross_origin_is_rejected(self):
        self.assertFalse(self.check("https://attacker.example", "127.0.0.1:8000"))

    def test_untrusted_host_is_rejected_even_when_origin_matches(self):
        self.assertFalse(self.check("https://attacker.example", "attacker.example"))


from backend.auth import AuthError, AuthStore


class AuthenticationRouteIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_auth = server.AUTH
        self.previous_hosts = os.environ.get("KODRIXA_ALLOWED_HOSTS")
        self.previous_key = os.environ.get("KODRIXA_API_KEY")
        os.environ["KODRIXA_ALLOWED_HOSTS"] = "127.0.0.1,localhost"
        os.environ["KODRIXA_API_KEY"] = ""
        server.AUTH = AuthStore(str(pathlib.Path(self.temp.name) / "routes.sqlite3"))
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.origin = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)
        server.AUTH = self.previous_auth
        if self.previous_hosts is None:
            os.environ.pop("KODRIXA_ALLOWED_HOSTS", None)
        else:
            os.environ["KODRIXA_ALLOWED_HOSTS"] = self.previous_hosts
        if self.previous_key is None:
            os.environ.pop("KODRIXA_API_KEY", None)
        else:
            os.environ["KODRIXA_API_KEY"] = self.previous_key
        self.temp.cleanup()

    def request(self, method, path, payload=None, headers=None):
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        body = None
        if payload is not None:
            body = json.dumps(payload)
            request_headers.setdefault("Content-Type", "application/json")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        raw = response.read()
        response_headers = response.getheaders()
        connection.close()
        data = json.loads(raw.decode("utf-8")) if raw else {}
        return response.status, data, response_headers

    @staticmethod
    def cookie_map(response_headers):
        cookies = {}
        for name, value in response_headers:
            if name.lower() == "set-cookie":
                pair = value.split(";", 1)[0]
                key, cookie_value = pair.split("=", 1)
                cookies[key] = cookie_value
        return cookies

    def test_registration_sets_secure_session_shape_and_ai_requires_csrf(self):
        status, csrf_data, headers = self.request("GET", "/api/auth/csrf")
        self.assertEqual(status, 200)
        initial_cookie = self.cookie_map(headers)["kx_csrf"]
        status, user_data, headers = self.request(
            "POST",
            "/api/auth/register",
            {"email": "route-" + uuid.uuid4().hex + "@example.com", "password": "StrongPassword123"},
            {
                "Origin": self.origin,
                "Cookie": "kx_csrf=" + initial_cookie,
                "X-CSRF-Token": csrf_data["csrf"],
            },
        )
        self.assertEqual(status, 200)
        cookies = self.cookie_map(headers)
        self.assertIn("kx_session", cookies)
        self.assertIn("kx_csrf", cookies)
        session_cookie = next(v for n, v in headers if n.lower() == "set-cookie" and v.startswith("kx_session="))
        self.assertIn("HttpOnly", session_cookie)
        self.assertIn("SameSite=Strict", session_cookie)
        request_headers = {
            "Origin": self.origin,
            "Cookie": "kx_session=%s; kx_csrf=%s" % (cookies["kx_session"], cookies["kx_csrf"]),
            "X-CSRF-Token": "wrong-token",
        }
        status, _, _ = self.request(
            "POST", "/api/generate",
            {"description": "Create a counter", "language": "python"},
            request_headers,
        )
        self.assertEqual(status, 403)
        request_headers["X-CSRF-Token"] = cookies["kx_csrf"]
        status, data, _ = self.request(
            "POST", "/api/generate",
            {"description": "Create a counter", "language": "python"},
            request_headers,
        )
        self.assertEqual(status, 503)
        self.assertIn("Live AI is not configured", data["error"])

    def test_state_changing_auth_request_without_origin_is_rejected(self):
        status, csrf_data, headers = self.request("GET", "/api/auth/csrf")
        csrf = csrf_data["csrf"]
        cookie = self.cookie_map(headers)["kx_csrf"]
        status, _, _ = self.request(
            "POST", "/api/auth/register",
            {"email": "no-origin-" + uuid.uuid4().hex + "@example.com", "password": "StrongPassword123"},
            {"Cookie": "kx_csrf=" + cookie, "X-CSRF-Token": csrf},
        )
        self.assertEqual(status, 403)


class AuthenticationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AuthStore(str(pathlib.Path(self.temp.name) / "auth.sqlite3"))

    def tearDown(self):
        self.temp.cleanup()

    def test_registration_and_login(self):
        user = self.store.register("User@example.com", "securePass123")
        self.assertEqual(user["email"], "user@example.com")
        self.assertEqual(self.store.authenticate("USER@example.com", "securePass123")["id"], user["id"])

    def test_duplicate_email_is_rejected(self):
        self.store.register("user@example.com", "securePass123")
        with self.assertRaisesRegex(AuthError, "already exists"):
            self.store.register("USER@example.com", "securePass123")

    def test_weak_password_is_rejected(self):
        with self.assertRaisesRegex(AuthError, "12 and 128"):
            self.store.register("user@example.com", "weak123")

    def test_invalid_password_does_not_authenticate(self):
        self.store.register("user@example.com", "securePass123")
        self.assertIsNone(self.store.authenticate("user@example.com", "incorrect123"))

    def test_session_token_is_not_stored_in_plaintext_and_can_be_revoked(self):
        user = self.store.register("user@example.com", "securePass123")
        token, csrf = self.store.create_session(user["id"])
        self.assertEqual(self.store.get_session(token)["csrf"], csrf)
        with self.store._db() as db:
            stored = db.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"]
        self.assertNotEqual(stored, token)
        self.store.delete_session(token)
        self.assertIsNone(self.store.get_session(token))

    def test_sqlite_wal_and_synchronous_settings_apply_to_each_connection(self):
        with self.store._db() as db:
            journal = db.execute("PRAGMA journal_mode").fetchone()[0]
            synchronous = db.execute("PRAGMA synchronous").fetchone()[0]
        self.assertEqual(str(journal).lower(), "wal")
        self.assertEqual(synchronous, 1)  # SQLite NORMAL


    def test_active_sessions_are_bounded_per_user(self):
        user = self.store.register("sessions@example.com", "securePass123")
        for _ in range(11):
            self.store.create_session(user["id"])
        with self.store._db() as db:
            count = db.execute(
                "SELECT COUNT(*) AS count FROM sessions WHERE user_id=?", (user["id"],)
            ).fetchone()["count"]
        self.assertEqual(count, 10)


if __name__ == "__main__":
    unittest.main()
