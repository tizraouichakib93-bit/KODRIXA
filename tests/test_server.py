import importlib.util
import pathlib
import unittest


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


if __name__ == "__main__":
    unittest.main()
