import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.chaos_engine import _env_defaults  # noqa: E402


class ChaosEnvironmentDefaultsTests(unittest.TestCase):
    def test_namespaced_host_and_debug_variables_get_safe_values(self):
        profile = {"components": {"env_vars": ["AI_TUTOR_HOST", "AI_TUTOR_DEBUG", "FEATURE_FLAG"]}}

        self.assertEqual(
            _env_defaults(profile),
            {"AI_TUTOR_HOST": "127.0.0.1", "AI_TUTOR_DEBUG": "0", "FEATURE_FLAG": "1"},
        )

    def test_deliberately_omitted_variable_stays_omitted(self):
        profile = {"components": {"env_vars": ["AI_TUTOR_HOST", "AI_TUTOR_DEBUG"]}}

        self.assertEqual(_env_defaults(profile, exclude="AI_TUTOR_HOST"), {"AI_TUTOR_DEBUG": "0"})


if __name__ == "__main__":
    unittest.main()
