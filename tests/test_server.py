import importlib.util
import pathlib
import unittest
import tempfile
import os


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



from backend.auth import AuthError, AuthStore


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


if __name__ == "__main__":
    unittest.main()
