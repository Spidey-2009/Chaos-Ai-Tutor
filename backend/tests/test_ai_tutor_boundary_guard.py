import ast
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
AI_TUTOR_DIR = ROOT / "ai_tutor_backend"
sys.path.insert(0, str(AI_TUTOR_DIR))
sys.modules.setdefault("dotenv", types.SimpleNamespace(load_dotenv=lambda *args, **kwargs: None))

import ai_tutor  # noqa: E402
from prompts import create_prompt  # noqa: E402


class BoundaryFixTests(unittest.TestCase):
    def test_unexpected_input_adds_title_validation_before_route_side_effect(self):
        source = '''def do_POST(self):
    parsed_body = json.loads(body)
    if not isinstance(parsed_body, dict):
        self._send_json(400, {"error": "expected object"})
        return
    if self.path == "/drop":
        self._handle_drop()
        return
'''
        result = ai_tutor._ensure_boundary_title_guard(
            source, {"fault": "Unexpected / boundary values"}
        )

        ast.parse(result)
        title_check = result.index('"title" in parsed_body')
        route_action = result.index('if self.path == "/drop"')
        self.assertLess(title_check, route_action)
        self.assertIn("title must be a non-empty string", result)

    def test_unrelated_fault_does_not_change_replacement(self):
        code = "def handle(self):\n    return 1\n"
        self.assertEqual(
            ai_tutor._ensure_boundary_title_guard(code, {"fault": "Slow Response"}),
            code,
        )

    def test_malformed_main_guard_is_repaired(self):
        code = 'if __name__ == "==__main__":\n    run()\n'
        result = ai_tutor._sanitize_replacement_code(code)
        ast.parse(result)
        self.assertIn('if __name__ == "__main__":', result)

    def test_prompt_includes_probe_evidence_and_exact_fixture(self):
        prompt = create_prompt({
            "fault": "Unexpected / boundary values",
            "observed_result": {"outcome": "APPLICATION_FAILURE", "status": 503},
            "test_input": {"title": 12345},
        })
        self.assertIn("APPLICATION_FAILURE", prompt)
        self.assertIn("12345", prompt)
        self.assertIn("before route-specific side effects", prompt)


if __name__ == "__main__":
    unittest.main()
