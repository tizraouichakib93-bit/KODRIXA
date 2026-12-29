import importlib.util
import pathlib
import unittest
import tempfile
import os
import http.client
import json
import threading
import uuid
import stat
import time
from unittest.mock import patch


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

    def test_operation_payload_rejects_unrecognised_fields(self):
        with self.assertRaisesRegex(ValueError, "Unexpected field"):
            server.validate_payload("generate", {
                "description": "Print hello", "language": "python", "admin": True
            })

    def test_auth_payloads_reject_unknown_fields_and_require_exact_contracts(self):
        for route in ("/api/auth/register", "/api/auth/login"):
            with self.subTest(route=route):
                with self.assertRaisesRegex(ValueError, "Unexpected field"):
                    server.validate_auth_payload(route, {
                        "email": "user@example.com", "password": "StrongPassword123",
                        "role": "admin",
                    })
                with self.assertRaisesRegex(ValueError, "Missing or invalid field"):
                    server.validate_auth_payload(route, {"email": "user@example.com"})
        with self.assertRaisesRegex(ValueError, "Unexpected field"):
            server.validate_auth_payload("/api/auth/logout", {"force": True})
        server.validate_auth_payload("/api/auth/logout", {})
        server.validate_auth_payload("/api/auth/login/mfa", {"code": "123456"})
        server.validate_auth_payload("/api/auth/mfa/setup", {"password": "StrongPassword123"})
        server.validate_auth_payload("/api/auth/mfa/enable", {"code": "123456"})
        server.validate_auth_payload(
            "/api/auth/mfa/disable",
            {"password": "StrongPassword123", "code": "123456"},
        )
        server.validate_auth_payload(
            "/api/auth/password/reset/request", {"email": "user@example.com"}
        )
        server.validate_auth_payload(
            "/api/auth/password/reset/confirm",
            {"token": "t" * 43, "password": "StrongPassword123"},
        )

    def test_strict_request_json_rejects_duplicate_object_keys(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON object field"):
            server.parse_request_json(b'{"email":"first@example.com","email":"second@example.com"}')

    def test_strict_request_json_rejects_non_standard_numbers(self):
        for raw in (b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, "Non-standard JSON constant"):
                    server.parse_request_json(raw)

    def test_strict_request_json_rejects_excessive_nesting(self):
        raw = b"[" * 1200 + b"0" + b"]" * 1200
        with self.assertRaisesRegex(ValueError, "nested too deeply"):
            server.parse_request_json(raw)

    def test_strict_request_json_accepts_ordinary_json_objects(self):
        self.assertEqual(
            server.parse_request_json(b'{"email":"user@example.com","active":true}'),
            {"email": "user@example.com", "active": True},
        )

    def test_bounded_http_server_declares_concurrency_and_backlog_limits(self):
        self.assertEqual(server.BoundedThreadingHTTPServer.request_queue_size, 64)
        self.assertEqual(server.MAX_CONCURRENT_REQUESTS, 64)
        self.assertEqual(server.CLIENT_SOCKET_TIMEOUT, 10)
        self.assertEqual(server.MAX_CONCURRENT_PROVIDER_REQUESTS, 8)

    def test_account_rate_limit_is_shared_across_different_client_ips(self):
        with server.RATE_LOCK:
            server.RATE_BUCKETS.clear()
        first = object.__new__(server.Handler)
        first.client_address = ("192.0.2.10", 1000)
        second = object.__new__(server.Handler)
        second.client_address = ("198.51.100.20", 2000)
        self.assertFalse(first._rate_limited("account-ai", limit=1, identity="user:42"))
        self.assertTrue(second._rate_limited("account-ai", limit=1, identity="user:42"))

    def test_repository_ignores_private_runtime_files(self):
        import subprocess

        protected_paths = (
            "backend/kodrixa.sqlite3",
            "backend/kodrixa.sqlite3-wal",
            "backend/kodrixa.sqlite3-shm",
            ".env",
            "server.log",
            "backup.db",
            "private.p12",
        )
        for path in protected_paths:
            with self.subTest(path=path):
                result = subprocess.run(
                    ["git", "check-ignore", "--no-index", path],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, path + " is not ignored")

    def test_auth_database_cannot_be_placed_under_public_docs_root(self):
        public_path = pathlib.Path(server.ROOT) / "exposed.sqlite3"
        with self.assertRaisesRegex(RuntimeError, "outside the public docs"):
            server.validate_auth_db_path(str(public_path))

    def test_private_auth_database_path_is_allowed(self):
        private_path = pathlib.Path(tempfile.gettempdir()) / "kodrixa-private.sqlite3"
        self.assertEqual(server.validate_auth_db_path(str(private_path)), str(private_path))

    def test_public_bind_requires_https_hosts_and_shared_rate_limiting(self):
        names = (
            "KODRIXA_COOKIE_SECURE", "KODRIXA_ALLOWED_HOSTS",
            "KODRIXA_REDIS_URL", "KODRIXA_RATE_LIMIT_SECRET", "KODRIXA_ENV",
        )
        previous = {name: os.environ.get(name) for name in names}
        previous_limiter = server.SHARED_RATE_LIMITER
        try:
            os.environ["KODRIXA_ENV"] = "development"
            os.environ.pop("KODRIXA_COOKIE_SECURE", None)
            os.environ.pop("KODRIXA_ALLOWED_HOSTS", None)
            os.environ.pop("KODRIXA_REDIS_URL", None)
            os.environ.pop("KODRIXA_RATE_LIMIT_SECRET", None)
            with self.assertRaisesRegex(RuntimeError, "COOKIE_SECURE"):
                server.validate_runtime_config("0.0.0.0")
            os.environ["KODRIXA_COOKIE_SECURE"] = "1"
            with self.assertRaisesRegex(RuntimeError, "ALLOWED_HOSTS"):
                server.validate_runtime_config("0.0.0.0")
            os.environ["KODRIXA_ALLOWED_HOSTS"] = "app.example.com"
            with self.assertRaisesRegex(RuntimeError, "shared Redis"):
                server.validate_runtime_config("0.0.0.0")
            os.environ["KODRIXA_RATE_LIMIT_SECRET"] = "r" * 32
            os.environ["KODRIXA_REDIS_URL"] = "redis://redis:6379/0"
            with self.assertRaisesRegex(RuntimeError, "authenticated Redis"):
                server.validate_runtime_config("0.0.0.0")
            os.environ["KODRIXA_REDIS_URL"] = "redis://:secret@redis:6379/0"
            with patch.object(server, "RedisRateLimiter", return_value=object()) as limiter:
                self.assertTrue(server.validate_runtime_config("0.0.0.0"))
                limiter.assert_called_once_with("redis://:secret@redis:6379/0", "r" * 32)
            os.environ["KODRIXA_REDIS_URL"] = "redis://:secret@cache.example.com:6379/0"
            with self.assertRaisesRegex(RuntimeError, "TLS"):
                server.validate_runtime_config("0.0.0.0")
            os.environ["KODRIXA_REDIS_URL"] = "rediss://:secret@cache.example.com:6379/0?ssl_cert_reqs=none"
            with self.assertRaisesRegex(RuntimeError, "query or fragment"):
                server.validate_runtime_config("0.0.0.0")
        finally:
            server.SHARED_RATE_LIMITER = previous_limiter
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_static_blocklist_covers_encoded_dotfiles_and_database_files(self):
        handler = object.__new__(server.Handler)
        for path in ("/%2eenv", "/users.sqlite3", "/users.sqlite3-wal", "/backend/auth.py"):
            with self.subTest(path=path):
                handler.path = path
                self.assertTrue(handler._blocked_static())




class LanguagePromptTests(unittest.TestCase):
    def test_exactly_the_original_fifteen_languages_are_allowlisted(self):
        expected = {
            "c", "cpp", "csharp", "java", "javascript", "typescript", "go",
            "rust", "swift", "kotlin", "php", "python", "ruby", "sql", "html",
        }
        self.assertEqual(server.SUPPORTED_LANGUAGES, expected)
        self.assertEqual(set(server.LANGUAGE_GUIDANCE), expected)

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


class StaticPathSecurityTests(unittest.TestCase):
    def make_handler(self, public_root):
        handler = object.__new__(server.Handler)
        handler.directory = str(public_root)
        return handler

    def test_static_serving_rejects_symlink_to_file_outside_public_root(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            public_root = base / "docs"
            public_root.mkdir()
            secret = base / "private-secret.txt"
            secret.write_text("private data", encoding="utf-8")
            link = public_root / "public-looking.txt"
            try:
                link.symlink_to(secret)
            except (OSError, NotImplementedError) as exc:
                self.skipTest("symlinks are unavailable: " + str(exc))

            target = pathlib.Path(self.make_handler(public_root).translate_path("/public-looking.txt"))
            self.assertNotEqual(target, secret)
            self.assertFalse(target.exists())
            self.assertEqual(target.parent, public_root)

    def test_static_serving_rejects_symlink_to_sensitive_file_inside_public_root(self):
        with tempfile.TemporaryDirectory() as temp:
            public_root = pathlib.Path(temp)
            secret = public_root / ".env"
            secret.write_text("KODRIXA_API_KEY=not-for-public", encoding="utf-8")
            (public_root / "public-looking.txt").symlink_to(secret)

            target = pathlib.Path(self.make_handler(public_root).translate_path("/public-looking.txt"))
            self.assertNotEqual(target, secret)
            self.assertFalse(target.exists())

    def test_static_serving_rejects_directory_index_symlink_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            public_root = base / "docs"
            public_dir = public_root / "landing"
            public_dir.mkdir(parents=True)
            secret = base / "private-index.html"
            secret.write_text("private index", encoding="utf-8")
            try:
                (public_dir / "index.html").symlink_to(secret)
            except (OSError, NotImplementedError) as exc:
                self.skipTest("symlinks are unavailable: " + str(exc))

            target = pathlib.Path(self.make_handler(public_root).translate_path("/landing/"))
            self.assertNotEqual(target, public_dir)
            self.assertFalse(target.exists())
            self.assertEqual(target.parent, public_root)

    def test_static_serving_keeps_directory_with_normal_index_available(self):
        with tempfile.TemporaryDirectory() as temp:
            public_root = pathlib.Path(temp)
            public_dir = public_root / "landing"
            public_dir.mkdir()
            (public_dir / "index.html").write_text("public index", encoding="utf-8")

            target = pathlib.Path(self.make_handler(public_root).translate_path("/landing/"))
            self.assertEqual(target, public_dir.resolve())

    def test_static_serving_allows_normal_files_inside_public_root(self):
        with tempfile.TemporaryDirectory() as temp:
            public_root = pathlib.Path(temp)
            public_file = public_root / "index.html"
            public_file.write_text("public", encoding="utf-8")

            target = pathlib.Path(self.make_handler(public_root).translate_path("/index.html"))
            self.assertEqual(target, public_file.resolve())


class CookieAndHeaderHardeningTests(unittest.TestCase):
    class Headers:
        def __init__(self, values):
            self.values = values

        def get_all(self, name, default=None):
            return self.values.get(name, default if default is not None else [])

        def get(self, name, default=None):
            values = self.values.get(name, [])
            return values[0] if values else default

    def handler(self, values):
        result = object.__new__(server.Handler)
        result.headers = self.Headers(values)
        return result

    def test_security_cookie_is_rejected_when_duplicated(self):
        handler = self.handler({"Cookie": ["kx_session=trusted; kx_session=attacker"]})
        self.assertEqual(handler._cookie("kx_session"), "")

    def test_security_cookie_is_rejected_when_cookie_header_is_duplicated(self):
        handler = self.handler({"Cookie": ["kx_session=trusted", "kx_session=attacker"]})
        self.assertEqual(handler._cookie("kx_session"), "")

    def test_single_security_cookie_is_still_readable(self):
        handler = self.handler({"Cookie": ["kx_session=trusted"]})
        self.assertEqual(handler._cookie("kx_session"), "trusted")

    def test_duplicate_csrf_headers_are_rejected(self):
        handler = self.handler({
            "Cookie": ["kx_csrf=trusted-token"],
            "X-CSRF-Token": ["trusted-token", "attacker-token"],
        })
        self.assertFalse(handler._csrf_ok("trusted-token"))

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
    def check(origin, host, origins=None, hosts=None):
        class Headers:
            def __init__(self, values):
                self.values = values

            def get_all(self, name, default=None):
                return self.values.get(name, default if default is not None else [])

            def get(self, name, default=None):
                values = self.values.get(name, [])
                return values[0] if values else default

        values = {"Host": hosts if hosts is not None else [host]}
        if origins is not None:
            values["Origin"] = origins
        elif origin is not None:
            values["Origin"] = [origin]
        handler = object.__new__(server.Handler)
        handler.headers = Headers(values)
        return handler._same_origin()

    def test_matching_trusted_origin_is_accepted(self):
        self.assertTrue(self.check("http://127.0.0.1:8000", "127.0.0.1:8000"))

    def test_missing_origin_is_rejected(self):
        self.assertFalse(self.check(None, "127.0.0.1:8000"))

    def test_cross_origin_is_rejected(self):
        self.assertFalse(self.check("https://attacker.example", "127.0.0.1:8000"))

    def test_untrusted_host_is_rejected_even_when_origin_matches(self):
        self.assertFalse(self.check("https://attacker.example", "attacker.example"))

    def test_duplicate_origin_header_is_rejected(self):
        self.assertFalse(self.check(
            "http://127.0.0.1:8000",
            "127.0.0.1:8000",
            origins=["http://127.0.0.1:8000", "http://127.0.0.1:8000"],
        ))

    def test_duplicate_host_header_is_rejected(self):
        self.assertFalse(self.check(
            "http://127.0.0.1:8000",
            "127.0.0.1:8000",
            hosts=["127.0.0.1:8000", "127.0.0.1:8000"],
        ))

    def test_malformed_origin_port_is_rejected(self):
        self.assertFalse(self.check("http://127.0.0.1:invalid", "127.0.0.1:invalid"))


from backend.auth import AuthError, AuthStore


class AuthenticationRouteIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_auth = server.AUTH
        self.previous_workspace = server.WORKSPACE
        self.previous_hosts = os.environ.get("KODRIXA_ALLOWED_HOSTS")
        self.previous_key = os.environ.get("KODRIXA_API_KEY")
        self.previous_cookie_secure = os.environ.get("KODRIXA_COOKIE_SECURE")
        self.previous_mfa_key = os.environ.get("KODRIXA_MFA_ENCRYPTION_KEY")
        os.environ["KODRIXA_ALLOWED_HOSTS"] = "127.0.0.1,localhost"
        os.environ["KODRIXA_API_KEY"] = ""
        os.environ.pop("KODRIXA_COOKIE_SECURE", None)
        with server.RATE_LOCK:
            server.RATE_BUCKETS.clear()
        route_db = str(pathlib.Path(self.temp.name) / "routes.sqlite3")
        server.AUTH = AuthStore(route_db)
        from backend.workspace import WorkspaceStore
        server.WORKSPACE = WorkspaceStore(route_db)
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
        server.WORKSPACE = self.previous_workspace
        if self.previous_hosts is None:
            os.environ.pop("KODRIXA_ALLOWED_HOSTS", None)
        else:
            os.environ["KODRIXA_ALLOWED_HOSTS"] = self.previous_hosts
        if self.previous_key is None:
            os.environ.pop("KODRIXA_API_KEY", None)
        else:
            os.environ["KODRIXA_API_KEY"] = self.previous_key
        if self.previous_cookie_secure is None:
            os.environ.pop("KODRIXA_COOKIE_SECURE", None)
        else:
            os.environ["KODRIXA_COOKIE_SECURE"] = self.previous_cookie_secure
        if self.previous_mfa_key is None:
            os.environ.pop("KODRIXA_MFA_ENCRYPTION_KEY", None)
        else:
            os.environ["KODRIXA_MFA_ENCRYPTION_KEY"] = self.previous_mfa_key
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
        content_type = response.getheader("Content-Type", "")
        if raw and "application/json" in content_type.lower():
            data = json.loads(raw.decode("utf-8"))
        else:
            data = raw.decode("utf-8", errors="replace") if raw else {}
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

    def register_session(self, email):
        status, csrf_data, headers = self.request("GET", "/api/auth/csrf")
        self.assertEqual(status, 200)
        csrf_cookie = self.cookie_map(headers)["kx_csrf"]
        status, data, headers = self.request(
            "POST", "/api/auth/register",
            {"email": email, "password": "StrongPassword123"},
            {"Origin": self.origin, "Cookie": "kx_csrf=" + csrf_cookie,
             "X-CSRF-Token": csrf_data["csrf"]},
        )
        self.assertEqual(status, 200)
        cookies = self.cookie_map(headers)
        return cookies["kx_session"], cookies["kx_csrf"], data["csrf"]

    def test_workspace_projects_are_authenticated_private_and_versioned(self):
        alice_session, alice_cookie, alice_csrf = self.register_session(
            "workspace-alice-" + uuid.uuid4().hex + "@example.com"
        )
        headers = {
            "Origin": self.origin,
            "Cookie": "kx_session=" + alice_session + "; kx_csrf=" + alice_cookie,
            "X-CSRF-Token": alice_csrf,
        }
        payload = {"title": "My code", "description": "A test project",
                   "language": "python", "code": "print('hello')"}
        status, data, _ = self.request("POST", "/api/workspace/projects", payload, headers)
        self.assertEqual(status, 201)
        project = data["project"]
        self.assertEqual(project["version"], 1)
        status, revision_data, _ = self.request(
            "GET", "/api/workspace/projects/" + str(project["id"]) + "/revisions/1", headers=headers
        )
        self.assertEqual(status, 200)
        self.assertEqual(revision_data["revision"]["code"], "print('hello')")

        status, data, _ = self.request("GET", "/api/workspace/projects", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in data["projects"]], [project["id"]])

        stale = dict(payload, id=project["id"], version=1, code="stale")
        status, data, _ = self.request("POST", "/api/workspace/save", stale, headers)
        self.assertEqual(status, 200)
        status, conflict, _ = self.request("POST", "/api/workspace/save", stale, headers)
        self.assertEqual(status, 409)
        self.assertTrue(conflict["conflict"])

        bob_session, bob_cookie, bob_csrf = self.register_session(
            "workspace-bob-" + uuid.uuid4().hex + "@example.com"
        )
        bob_headers = {
            "Cookie": "kx_session=" + bob_session + "; kx_csrf=" + bob_cookie,
            "X-CSRF-Token": bob_csrf,
        }
        status, data, _ = self.request("GET", "/api/workspace/projects", headers=bob_headers)
        self.assertEqual(status, 200)
        self.assertEqual(data["projects"], [])
        status, data, _ = self.request(
            "GET", "/api/workspace/projects/" + str(project["id"]), headers=bob_headers
        )
        self.assertEqual(status, 404)
        status, data, _ = self.request(
            "GET", "/api/workspace/projects/" + str(project["id"]) + "/revisions/1", headers=bob_headers
        )
        self.assertEqual(status, 404)

    def test_get_requests_reject_unlisted_host_headers(self):
        status, data, _ = self.request("GET", "/api/health", headers={"Host": "attacker.example"})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"], "Unrecognized host.")

    def test_workspace_read_routes_are_rate_limited_before_database_access(self):
        with patch.object(server.Handler, "_rate_limited", autospec=True, return_value=True) as limiter:
            status, data, _ = self.request("GET", "/api/workspace/projects")
        self.assertEqual(status, 429)
        self.assertIn("Too many project read requests", data["error"])
        self.assertEqual(limiter.call_args.args[1:], ("workspace-read", 120, 60))

    def test_authentication_read_routes_are_rate_limited_before_session_access(self):
        for path in ("/api/auth/csrf", "/api/auth/me"):
            with self.subTest(path=path):
                with patch.object(server.Handler, "_rate_limited", autospec=True, return_value=True) as limiter:
                    status, data, _ = self.request("GET", path)
                self.assertEqual(status, 429)
                self.assertIn("Too many account read requests", data["error"])
                self.assertEqual(limiter.call_args.args[1:], ("auth-read", 60, 60))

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
        csrf_cookie = next(v for n, v in headers if n.lower() == "set-cookie" and v.startswith("kx_csrf="))
        self.assertIn("HttpOnly", csrf_cookie)
        self.assertIn("SameSite=Strict", csrf_cookie)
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


    def test_static_assets_have_bounded_cache_policy_and_html_revalidates(self):
        status, _, headers = self.request("GET", "/styles.css")
        values = {name.lower(): value for name, value in headers}
        self.assertEqual(status, 200)
        self.assertEqual(values.get("cache-control"), "public, max-age=3600")
        status, _, headers = self.request("GET", "/index.html")
        values = {name.lower(): value for name, value in headers}
        self.assertEqual(status, 200)
        self.assertEqual(values.get("cache-control"), "no-cache")

    def test_security_headers_and_https_only_hsts(self):
        status, _, headers = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        values = {name.lower(): value for name, value in headers}
        self.assertIn("default-src 'self'", values["content-security-policy"])
        self.assertIn("frame-ancestors 'none'", values["content-security-policy"])
        self.assertIn("frame-src 'none'", values["content-security-policy"])
        self.assertIn("manifest-src 'self'", values["content-security-policy"])
        self.assertEqual(values["x-content-type-options"], "nosniff")
        self.assertEqual(values["x-frame-options"], "DENY")
        self.assertEqual(values["referrer-policy"], "strict-origin-when-cross-origin")
        self.assertEqual(values["permissions-policy"], "camera=(), microphone=(), geolocation=()")
        self.assertEqual(values["cross-origin-opener-policy"], "same-origin")
        self.assertEqual(values["cross-origin-resource-policy"], "same-origin")
        self.assertNotIn("strict-transport-security", values)

        os.environ["KODRIXA_COOKIE_SECURE"] = "1"
        status, _, headers = self.request("GET", "/api/health")
        values = {name.lower(): value for name, value in headers}
        self.assertEqual(status, 200)
        self.assertEqual(values["strict-transport-security"], "max-age=31536000")

    def test_secure_cookie_mode_rejects_http_origin(self):
        os.environ["KODRIXA_COOKIE_SECURE"] = "1"
        status, data, headers = self.request("GET", "/api/auth/csrf")
        self.assertEqual(status, 200)
        token = data["csrf"]
        cookie = self.cookie_map(headers)["kx_csrf"]
        status, _, _ = self.request(
            "POST", "/api/auth/login",
            {"email": "missing@example.com", "password": "WrongPassword123"},
            {"Origin": self.origin, "Cookie": "kx_csrf=" + cookie, "X-CSRF-Token": token},
        )
        self.assertEqual(status, 403)

    def test_chunked_transfer_encoding_is_rejected(self):
        status, data, _ = self.request(
            "POST", "/api/auth/login",
            {"email": "missing@example.com", "password": "WrongPassword123"},
            {"Origin": self.origin, "Transfer-Encoding": "chunked"},
        )
        self.assertEqual(status, 400)
        self.assertIn("Transfer-Encoding", data["error"])

    def test_malformed_content_length_is_rejected(self):
        body = json.dumps({"email": "missing@example.com", "password": "WrongPassword123"})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", "/api/auth/login")
        connection.putheader("Origin", self.origin)
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", "+" + str(len(body)))
        connection.endheaders(body.encode("utf-8"))
        response = connection.getresponse()
        data = json.loads(response.read().decode("utf-8"))
        connection.close()
        self.assertEqual(response.status, 400)
        self.assertIn("Content-Length", data["error"])

    def test_mfa_setup_and_verification_attempts_are_rate_limited_per_account(self):
        from cryptography.fernet import Fernet

        os.environ["KODRIXA_MFA_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
        session, csrf_cookie, csrf_token = self.register_session(
            "mfa-limit-" + uuid.uuid4().hex + "@example.com"
        )
        headers = {
            "Origin": self.origin,
            "Cookie": "kx_session=" + session + "; kx_csrf=" + csrf_cookie,
            "X-CSRF-Token": csrf_token,
        }
        status, _, _ = self.request(
            "POST", "/api/auth/mfa/setup",
            {"password": "StrongPassword123"}, headers,
        )
        self.assertEqual(status, 200)

        for _ in range(server.MFA_ACCOUNT_RATE_LIMIT - 1):
            status, _, _ = self.request(
                "POST", "/api/auth/mfa/enable", {"code": "999999"}, headers,
            )
            self.assertEqual(status, 400)
        status, data, _ = self.request(
            "POST", "/api/auth/mfa/enable", {"code": "999999"}, headers,
        )
        self.assertEqual(status, 429)
        self.assertIn("MFA attempts", data["error"])

    def test_login_attempts_are_rate_limited_separately(self):
        status, csrf_data, headers = self.request("GET", "/api/auth/csrf")
        self.assertEqual(status, 200)
        cookie = self.cookie_map(headers)["kx_csrf"]
        request_headers = {
            "Origin": self.origin,
            "Cookie": "kx_csrf=" + cookie,
            "X-CSRF-Token": csrf_data["csrf"],
        }
        statuses = []
        for _ in range(server.AUTH_LOGIN_RATE_LIMIT + 1):
            status, _, _ = self.request(
                "POST", "/api/auth/login",
                {"email": "missing-" + uuid.uuid4().hex + "@example.com", "password": "WrongPassword123"},
                request_headers,
            )
            statuses.append(status)
        self.assertEqual(statuses[:-1], [401] * server.AUTH_LOGIN_RATE_LIMIT)
        self.assertEqual(statuses[-1], 429)

    def test_static_html_pages_ship_a_restrictive_csp_meta_policy(self):
        pages = list(pathlib.Path(server.ROOT).glob("*.html"))
        self.assertGreaterEqual(len(pages), 8)
        for page in pages:
            with self.subTest(page=page.name):
                content = page.read_text(encoding="utf-8")
                self.assertIn('http-equiv="Content-Security-Policy"', content)
                self.assertIn("script-src &#39;self&#39;", content)
                self.assertIn("upgrade-insecure-requests", content)
                if page.name == "account.html":
                    self.assertIn('<meta name="referrer" content="no-referrer">', content)
                else:
                    self.assertIn('<meta name="referrer" content="strict-origin-when-cross-origin">', content)


class AuthenticationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AuthStore(str(pathlib.Path(self.temp.name) / "auth.sqlite3"))

    def tearDown(self):
        self.temp.cleanup()

    @unittest.skipUnless(os.name == "posix", "POSIX file permission semantics are required")
    def test_auth_database_file_permissions_are_owner_only(self):
        mode = stat.S_IMODE(os.stat(self.store.path).st_mode)
        self.assertEqual(mode, 0o600)

    @unittest.skipUnless(os.name == "posix", "POSIX file permission semantics are required")
    def test_auth_store_fails_closed_when_private_file_permissions_cannot_be_set(self):
        path = str(pathlib.Path(self.temp.name) / "permissions-fail.sqlite3")
        with patch("backend.auth.os.chmod", side_effect=PermissionError("permission denied")):
            with self.assertRaisesRegex(RuntimeError, "Cannot enforce private permissions"):
                AuthStore(path)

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




class HostAllowlistConfigTests(unittest.TestCase):
    def setUp(self):
        self.previous = os.environ.get("KODRIXA_ALLOWED_HOSTS")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("KODRIXA_ALLOWED_HOSTS", None)
        else:
            os.environ["KODRIXA_ALLOWED_HOSTS"] = self.previous

    def test_wildcard_and_url_like_host_entries_fail_closed_even_on_loopback(self):
        for value in ("*", "0.0.0.0", "::", "app.example.com:443",
                      "https://app.example.com", "app.example.com/path", ""):
            with self.subTest(value=value):
                os.environ["KODRIXA_ALLOWED_HOSTS"] = value
                with self.assertRaises(RuntimeError):
                    server.validate_runtime_config("127.0.0.1")

    def test_explicit_hostnames_and_ip_addresses_are_normalized(self):
        os.environ["KODRIXA_ALLOWED_HOSTS"] = "App.Example.com,127.0.0.1,[::1]"
        self.assertEqual(
            server.parse_allowed_hosts(os.environ["KODRIXA_ALLOWED_HOSTS"]),
            {"app.example.com", "127.0.0.1", "::1"},
        )
        self.assertTrue(server.validate_runtime_config("127.0.0.1"))


class BoundedResourceTests(unittest.TestCase):
    def test_provider_semaphore_has_a_fixed_nonblocking_capacity(self):
        acquired = []
        try:
            for _ in range(server.MAX_CONCURRENT_PROVIDER_REQUESTS):
                self.assertTrue(server.PROVIDER_SLOTS.acquire(blocking=False))
                acquired.append(True)
            self.assertFalse(server.PROVIDER_SLOTS.acquire(blocking=False))
        finally:
            for _ in acquired:
                server.PROVIDER_SLOTS.release()

    def test_rate_limit_buckets_are_bounded_and_refresh_active_entries(self):
        original_max = server.MAX_RATE_BUCKETS
        try:
            server.MAX_RATE_BUCKETS = 2
            with server.RATE_LOCK:
                server.RATE_BUCKETS.clear()
            def handler(ip):
                instance = object.__new__(server.Handler)
                instance.client_address = (ip, 1000)
                return instance
            first, second, third = handler("192.0.2.1"), handler("192.0.2.2"), handler("192.0.2.3")
            self.assertFalse(first._rate_limited(limit=10))
            self.assertFalse(second._rate_limited(limit=10))
            self.assertFalse(first._rate_limited(limit=10))
            self.assertFalse(third._rate_limited(limit=10))
            with server.RATE_LOCK:
                self.assertEqual(len(server.RATE_BUCKETS), 2)
                self.assertIn(("192.0.2.1", "api"), server.RATE_BUCKETS)
                self.assertIn(("192.0.2.3", "api"), server.RATE_BUCKETS)
                self.assertNotIn(("192.0.2.2", "api"), server.RATE_BUCKETS)
        finally:
            server.MAX_RATE_BUCKETS = original_max
            with server.RATE_LOCK:
                server.RATE_BUCKETS.clear()



class AccountRecoveryAndMfaTests(unittest.TestCase):
    @staticmethod
    def totp_code(secret, now=None):
        import base64
        import hmac
        current = int((time.time() if now is None else now) // 30)
        padded = secret + ("=" * ((8 - len(secret) % 8) % 8))
        key = base64.b32decode(padded, casefold=True)
        digest = hmac.new(key, current.to_bytes(8, "big"), "sha1").digest()
        offset = digest[-1] & 0x0F
        binary = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
        return f"{binary % 1_000_000:06d}"

    def setUp(self):
        from cryptography.fernet import Fernet
        self.temp = tempfile.TemporaryDirectory()
        self.store = AuthStore(str(pathlib.Path(self.temp.name) / "accounts.sqlite3"))
        self.key = Fernet.generate_key().decode("ascii")
        self.user = self.store.register("mfa@example.com", "StrongPassword123")

    def tearDown(self):
        self.temp.cleanup()

    def test_mfa_secret_is_encrypted_and_totp_setup_generates_one_time_recovery_codes(self):
        secret = self.store.start_mfa_setup(self.user["id"], self.key)
        with self.store._db() as db:
            encrypted = db.execute(
                "SELECT mfa_secret_encrypted,mfa_enabled FROM users WHERE id=?",
                (self.user["id"],),
            ).fetchone()
        self.assertNotEqual(encrypted["mfa_secret_encrypted"], secret)
        self.assertEqual(encrypted["mfa_enabled"], 0)

        codes = self.store.confirm_mfa_setup(
            self.user["id"], self.totp_code(secret), self.key
        )
        self.assertEqual(len(codes), 10)
        self.assertTrue(all(len(code) == 39 for code in codes))
        self.assertTrue(self.store.authenticate("mfa@example.com", "StrongPassword123")["mfa_enabled"])
        # The setup TOTP counter is recorded and cannot be replayed.
        self.assertFalse(self.store.verify_mfa(
            self.user["id"], self.totp_code(secret), self.key
        ))

        self.assertTrue(self.store.verify_mfa(self.user["id"], codes[0], self.key))
        self.assertFalse(self.store.verify_mfa(self.user["id"], codes[0], self.key))

    def test_mfa_login_challenge_is_short_lived_single_use_and_accepts_backup_code(self):
        secret = self.store.start_mfa_setup(self.user["id"], self.key)
        codes = self.store.confirm_mfa_setup(
            self.user["id"], self.totp_code(secret), self.key
        )
        challenge = self.store.create_mfa_challenge(self.user["id"])
        verified = self.store.complete_mfa_challenge(challenge, codes[0], self.key)
        self.assertEqual(verified["id"], self.user["id"])
        self.assertTrue(verified["mfa_enabled"])
        self.assertIsNone(self.store.complete_mfa_challenge(challenge, codes[1], self.key))

    def test_password_reset_is_single_use_and_revokes_existing_sessions(self):
        session, _csrf = self.store.create_session(self.user["id"])
        reset = self.store.create_password_reset("MFA@example.com")
        self.assertIsNotNone(reset)
        email, token = reset
        self.assertEqual(email, "mfa@example.com")

        self.assertTrue(self.store.consume_password_reset(token, "NewSecurePassword456"))
        self.assertIsNone(self.store.get_session(session))
        self.assertIsNone(self.store.authenticate("mfa@example.com", "StrongPassword123"))
        self.assertIsNotNone(self.store.authenticate("mfa@example.com", "NewSecurePassword456"))
        self.assertFalse(self.store.consume_password_reset(token, "AnotherSecurePassword789"))

    def test_unknown_email_does_not_create_a_password_reset_token(self):
        self.assertIsNone(self.store.create_password_reset("nobody@example.com"))
        with self.store._db() as db:
            count = db.execute("SELECT COUNT(*) FROM password_reset_tokens").fetchone()[0]
        self.assertEqual(count, 0)

    def test_password_reset_rejects_weak_new_password_without_consuming_token(self):
        _email, token = self.store.create_password_reset("mfa@example.com")
        with self.assertRaisesRegex(AuthError, "12 and 128"):
            self.store.consume_password_reset(token, "weak1")
        self.assertTrue(self.store.consume_password_reset(token, "StrongReplacement789"))

    def test_mfa_disable_requires_password_and_a_valid_one_time_factor(self):
        secret = self.store.start_mfa_setup(self.user["id"], self.key)
        codes = self.store.confirm_mfa_setup(
            self.user["id"], self.totp_code(secret), self.key
        )
        session, _csrf = self.store.create_session(self.user["id"])
        self.assertFalse(self.store.disable_mfa(
            self.user["id"], "wrong-password-123", codes[0], self.key, session
        ))
        self.assertTrue(self.store.disable_mfa(
            self.user["id"], "StrongPassword123", codes[0], self.key, session
        ))
        self.assertFalse(self.store.authenticate("mfa@example.com", "StrongPassword123")["mfa_enabled"])
        self.assertIsNotNone(self.store.get_session(session))


class SharedProxyIdentityTests(unittest.TestCase):
    class Headers:
        def __init__(self, values):
            self.values = values

        def get_all(self, name, default=None):
            return self.values.get(name, default if default is not None else [])

    def test_forwarded_client_address_is_trusted_only_from_configured_proxy_ip(self):
        previous = os.environ.get("KODRIXA_TRUSTED_PROXY_CIDRS")
        try:
            os.environ["KODRIXA_TRUSTED_PROXY_CIDRS"] = "172.30.0.2/32"
            trusted = object.__new__(server.Handler)
            trusted.client_address = ("172.30.0.2", 1234)
            trusted.headers = self.Headers({"X-Forwarded-For": ["198.51.100.77"]})
            self.assertEqual(trusted._client_ip(), "198.51.100.77")

            untrusted = object.__new__(server.Handler)
            untrusted.client_address = ("198.51.100.20", 1234)
            untrusted.headers = self.Headers({"X-Forwarded-For": ["203.0.113.99"]})
            self.assertEqual(untrusted._client_ip(), "198.51.100.20")
        finally:
            if previous is None:
                os.environ.pop("KODRIXA_TRUSTED_PROXY_CIDRS", None)
            else:
                os.environ["KODRIXA_TRUSTED_PROXY_CIDRS"] = previous



class ProductionSecurityConfigurationTests(unittest.TestCase):
    def test_trusted_proxy_cidrs_require_single_exact_addresses(self):
        self.assertEqual(
            [str(network) for network in server.parse_trusted_proxy_cidrs("172.30.0.2/32")],
            ["172.30.0.2/32"],
        )
        for value in ("0.0.0.0/0", "172.30.0.0/24", "invalid"):
            with self.subTest(value=value):
                with self.assertRaises(RuntimeError):
                    server.parse_trusted_proxy_cidrs(value)

    def test_production_startup_fails_closed_when_required_configuration_is_missing(self):
        required = (
            "KODRIXA_REDIS_URL", "KODRIXA_REDIS_PASSWORD",
            "KODRIXA_RATE_LIMIT_SECRET", "KODRIXA_MFA_ENCRYPTION_KEY",
            "KODRIXA_PUBLIC_URL", "KODRIXA_SMTP_HOST",
            "KODRIXA_SMTP_USER", "KODRIXA_SMTP_PASSWORD",
            "KODRIXA_SMTP_FROM",
        )
        values = {"KODRIXA_ENV": "production"}
        values.update({name: "" for name in required})
        with patch.dict(os.environ, values, clear=False):
            with self.assertRaisesRegex(RuntimeError, "Production configuration is missing"):
                server.validate_runtime_config("127.0.0.1")

    def test_configured_redis_failure_rejects_request_without_local_fallback(self):
        previous = server.SHARED_RATE_LIMITER
        server.SHARED_RATE_LIMITER = None
        try:
            instance = object.__new__(server.Handler)
            instance.client_address = ("192.0.2.90", 1234)
            with patch.dict(os.environ, {
                "KODRIXA_REDIS_URL": "redis://:a" + "b" * 63 + "@redis:6379/0",
                "KODRIXA_RATE_LIMIT_SECRET": "r" * 32,
            }, clear=False):
                with patch.object(server, "RedisRateLimiter", side_effect=RuntimeError("Redis down")):
                    self.assertTrue(instance._rate_limited("test", limit=10, window=60))
            with server.RATE_LOCK:
                self.assertNotIn(("192.0.2.90", "test"), server.RATE_BUCKETS)
        finally:
            server.SHARED_RATE_LIMITER = previous


class TotpPrimitiveTests(unittest.TestCase):
    def make_code(self, secret, timestamp):
        import base64
        import hashlib
        import hmac
        padded = secret + ("=" * ((8 - len(secret) % 8) % 8))
        key = base64.b32decode(padded, casefold=True)
        counter = int(timestamp // 30)
        digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
        offset = digest[-1] & 15
        binary = int.from_bytes(digest[offset:offset + 4], "big") & 0x7fffffff
        return f"{binary % 1_000_000:06d}"

    def test_totp_verification_accepts_time_window_and_rejects_replay_and_bad_codes(self):
        from backend.security_features import new_totp_secret, verify_totp
        secret = new_totp_secret()
        timestamp = int(time.time())
        code = self.make_code(secret, timestamp)
        counter = verify_totp(secret, code, now=timestamp)
        self.assertEqual(counter, timestamp // 30)
        self.assertIsNone(verify_totp(secret, code, now=timestamp, minimum_counter=counter))
        self.assertIsNone(verify_totp(secret, "12x456", now=timestamp))
        self.assertIsNone(verify_totp(secret, "00000000", now=timestamp))


if __name__ == "__main__":
    unittest.main()
