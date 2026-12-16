"""Startup diagnostic contract tests; these exercise errors, not agent success."""
import unittest

from controllers.startup_diagnostics import startup_failure, startup_error_description, validate_diagnostic


class StartupDiagnosticTests(unittest.TestCase):
    def test_direct_missing_module(self):
        try:
            __import__("parallax_test_intentionally_absent_dependency")
        except ModuleNotFoundError as exc:
            code, detail = startup_failure(exc, "agent_hub")
        self.assertEqual(code, "dependency_missing")
        self.assertEqual(detail["missing_module"], "parallax_test_intentionally_absent_dependency")

    def test_wrapped_missing_module(self):
        code, detail = startup_failure(RuntimeError("wrapped"), "reasoning",
                                       "ModuleNotFoundError: No module named 'pgmpy'")
        self.assertEqual(code, "dependency_missing")
        self.assertEqual(detail, {"component": "reasoning", "exception": "ModuleNotFoundError",
                                  "missing_module": "pgmpy"})
        self.assertIn("Reasoning Agent", startup_error_description(code, detail))
        self.assertIn("pgmpy", startup_error_description(code, detail))

    def test_wrapped_constructor_error_is_not_missing_dependency(self):
        code, detail = startup_failure(RuntimeError("wrapped"), "planning",
                                       "ValueError: private config path and values")
        self.assertEqual(code, "initialization_failed")
        self.assertEqual(detail, {"component": "planning", "exception": "ValueError"})
        self.assertNotIn("private", startup_error_description(code, detail))

    def test_reject_unsafe_diagnostics(self):
        base = {"component": "reasoning", "exception": "ModuleNotFoundError"}
        for invalid in ({**base, "missing_module": "C:/private"},
                        {**base, "missing_module": "x" * 161},
                        {**base, "missing_module": "x\ny"},
                        {**base, "component": "private"},
                        {**base, "exception": "ValueError", "missing_module": "numpy"},
                        {**base, "extra": "private"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_diagnostic(invalid)
