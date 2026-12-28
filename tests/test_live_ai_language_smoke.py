import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tests" / "live_ai_language_smoke.py"
SPEC = importlib.util.spec_from_file_location("kodrixa_live_ai_smoke", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class LiveAICompilerMatrixTests(unittest.TestCase):
    def test_matrix_covers_exactly_the_fifteen_new_languages(self):
        expected = {
            "dart", "scala", "r", "lua", "perl", "bash", "powershell", "elixir",
            "haskell", "julia", "matlab", "objectivec", "fsharp", "vbnet", "groovy",
        }
        self.assertEqual(set(MODULE.TARGETS), expected)
        self.assertEqual(set(MODULE.PROMPTS), expected)

    def test_each_language_has_a_toolchain_and_source_filename(self):
        for language, (filename, command, description) in MODULE.TARGETS.items():
            with self.subTest(language=language):
                self.assertTrue(filename)
                self.assertTrue(description)
                if language != "vbnet":
                    self.assertTrue(command)

    def test_expected_output_parser_accepts_only_one_integer_per_line(self):
        output = "Starting...\n0\n1\n1\n2\n3\nFinished.\n"
        self.assertEqual(MODULE.output_numbers(output), ["0", "1", "1", "2", "3"])
        self.assertEqual(MODULE.output_numbers("value 0, value 1, value 2"), [])

    def test_live_matrix_requires_an_explicit_provider_key(self):
        self.assertNotEqual(MODULE.main(), 0)


if __name__ == "__main__":
    unittest.main()
