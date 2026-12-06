import ast

from app.tutor_context import _build_http_json_handler_fix


HTTP_SOURCE_WITH_REPLY = '''
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
 def reply(self, code, obj): pass
 def do_GET(self): pass
'''


def test_stdlib_http_input_fix_is_parseable_and_uses_existing_reply_helper():
    fix = _build_http_json_handler_fix("malformed_request", "python", HTTP_SOURCE_WITH_REPLY)
    assert fix and fix["method"] == "validated_builtin"
    ast.parse(fix["code"])
    assert "self.reply(400" in fix["code"]
    assert "self.reply(413" in fix["code"]
    assert "self.reply(415" in fix["code"]
    assert "json.loads(raw_body)" in fix["code"]
    assert "json.loads(1)" not in fix["code"]


def test_stdlib_http_fix_adds_json_response_method_when_missing():
    fix = _build_http_json_handler_fix("boundary_input", "python", HTTP_SOURCE_WITH_REPLY.replace("def reply(self, code, obj): pass", ""))
    assert fix
    ast.parse(fix["code"])
    assert "def _send_json(self, code, obj):" in fix["code"]
    assert "self._send_json(400" in fix["code"]


def test_non_http_and_non_input_faults_do_not_get_the_generic_handler():
    assert _build_http_json_handler_fix("slow_response", "python", HTTP_SOURCE_WITH_REPLY) is None
    assert _build_http_json_handler_fix("malformed_request", "javascript", HTTP_SOURCE_WITH_REPLY) is None
