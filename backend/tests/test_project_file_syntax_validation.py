import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import api  # noqa: E402
from app.api import _validate_project_file_syntax  # noqa: E402
from app.http_framework import HTTPError  # noqa: E402


class ProjectFileSyntaxValidationTests(unittest.TestCase):
    def test_valid_python_is_accepted(self):
        _validate_project_file_syntax("app.py", "def ready():\n    return True\n")

    def test_indentation_error_is_rejected_with_line_number(self):
        with self.assertRaises(HTTPError) as caught:
            _validate_project_file_syntax("app.py", "class H:\n    def ready(self):\n  return True\n")
        self.assertEqual(caught.exception.status, 422)
        self.assertIn("line 3", caught.exception.message)

    def test_non_python_files_are_not_parsed_as_python(self):
        _validate_project_file_syntax("app.js", "function ready( {\n")

    def test_validation_route_reports_syntax_error_without_saving(self):
        # Keep the temp directory under the repository: Windows sandbox temp
        # folders can deny cleanup even when the test itself succeeds.
        test_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory(dir=test_root) as storage:
            req = type("Req", (), {
                "params": {"id": "p1"},
                "json": lambda self: {"path": "app.py", "content": "def broken(:\n    pass\n"},
            })()
            project = {"id": "p1", "storage_path": storage}
            with mock.patch.object(api, "_owned_project", return_value=project):
                with self.assertRaises(HTTPError) as caught:
                    api.validate_project_file(req)
            self.assertEqual(caught.exception.status, 422)
            self.assertFalse(os.path.exists(os.path.join(storage, "app.py")))


if __name__ == "__main__":
    unittest.main()
