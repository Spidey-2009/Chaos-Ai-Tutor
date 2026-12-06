import assert from 'node:assert/strict';
import { ensureBoundaryTitleValidation, mergePythonFunctionFix, mergePythonMethodSnippet, buildPythonHttpInputFix, hasUnreliablePythonFix } from '../src/utils/pythonFixMerge.js';

const initial = [
    'import os', '',
    'def do_GET(self):', '    return "old get"', '',
    'def do_POST(self):', '    return "old post"', '',
    'if __name__ == "__main__":', '    run()',
].join('\n');

const postFix = [
    'import os', '',
    'def do_GET(self):', '    return "old get"', '',
    'def do_POST(self):', '    return "fixed post"', '',
    'if __name__ == "__main__":', '    run()',
].join('\n');
const afterPostFix = mergePythonFunctionFix(initial, postFix, { full_file_code: initial, line: 7 });
assert.ok(afterPostFix.includes('fixed post'));

const getFix = [
    'import os', 'import json', '',
    'def do_GET(self):', '    return "fixed get"', '',
    'def do_POST(self):', '    return "fixed post"', '',
    'if __name__ == "__main__":', '    run()',
].join('\n');
const afterGetFix = mergePythonFunctionFix(afterPostFix, getFix, { full_file_code: afterPostFix, line: 4 });
assert.ok(afterGetFix.includes('fixed get'));
assert.ok(afterGetFix.includes('fixed post'), 'a later fix must preserve the earlier function fix');
assert.ok(afterGetFix.includes('if __name__ == "__main__":'), 'the server entry point must remain intact');
assert.ok(afterGetFix.includes('import json'), 'imports required by the replacement must be retained');
console.log('pythonFixMerge: scoped fixes accumulate and preserve imports/server entry point');

const missingPostHandler = [
    'import json,os',
    'from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer',
    'PORT=int(os.environ.get("PORT","8000"))',
    'class H(BaseHTTPRequestHandler):',
    ' def do_GET(self):',
    '  self.send_response(200)',
    '  self.end_headers()',
    '',
    'if __name__ == "__main__":',
    ' ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()',
].join('\n');
const proposedPostHandler = [
    'import json', 'import os',
    'from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer',
    'PORT = int(os.environ.get("PORT", "8000"))', '',
    'class H(BaseHTTPRequestHandler):',
    '    def _send_json(self, code, obj):',
    '        body = json.dumps(obj).encode()',
    '        self.send_response(code)',
    '        self.end_headers()',
    '        self.wfile.write(body)', '',
    '    def do_GET(self):',
    '        self._send_json(200, {"status": "ok"})', '',
    '    def do_POST(self):',
    '        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))',
    '        if not isinstance(data, dict):',
    '            self._send_json(400, {"error": "expected object"})',
    '            return',
    '        self._send_json(200, {"status": "ok"})', '',
    'if __name__ == "__main__":',
    '    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()',
].join('\n');
const validatedPostHandler = ensureBoundaryTitleValidation(proposedPostHandler);
const afterPostAddition = mergePythonFunctionFix(missingPostHandler, validatedPostHandler, {
    full_file_code: missingPostHandler,
    line: 3, // The fault locator points at the PORT line, outside any function.
});
assert.ok(afterPostAddition?.includes('def do_POST(self):'), 'a necessary missing handler must be added');
assert.ok(afterPostAddition.includes('def do_GET(self):'), 'an existing handler must not be overwritten');
assert.ok(afterPostAddition.includes('if __name__ == "__main__":'), 'the existing startup entry must be preserved');
assert.ok(afterPostAddition.includes('if isinstance(data, dict) and "title" in data'),
    'Unexpected Input must validate the numeric title field');
const postStart = afterPostAddition.indexOf('def do_POST(self):');
assert.ok(afterPostAddition.indexOf('title must be a non-empty string', postStart) <
    afterPostAddition.indexOf('self._send_json(200', postStart),
    'the invalid input must be rejected before the success response');
console.log('pythonFixMerge: adds a missing handler with boundary validation while preserving existing code');

const httpHandlerSource = [
    'import json,os',
    'from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer',
    'PORT=int(os.environ.get("PORT","8000"))',
    'class H(BaseHTTPRequestHandler):',
    ' def do_GET(self):',
    '  code,obj=(200,{"status":"ok"}) if self.path=="/health" else ((500,{"error":"intentional demo failure"}) if self.path=="/fail" else (404,{"error":"not found"}))',
    '  b=json.dumps(obj).encode();self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)',
    ' def log_message(self,*a):pass',
    'if __name__=="__main__":ThreadingHTTPServer(("0.0.0.0",PORT),H).serve_forever()',
].join('\n');
const methodOnlyFix = [
    'def do_POST(self):',
    '    try:',
    '        content_length = int(self.headers.get(\'Content-Length\', 0))',
    '        body = self.rfile.read(content_length) if content_length > 0 else b\'\'',
    '        if not body:',
    '            self._send_json(400, {"error": "Empty request body"})',
    '            return',
    '        self._send_json(200, {"status": "accepted"})',
    '    except Exception:',
    '        self._send_json(500, {"error": "Internal server error"})',
    ' def _send_json(self, code, obj):',
    '    body = json.dumps(obj).encode()',
    '    self.send_response(code)',
    '    self.send_header("Content-Type", "application/json")',
    '    self.send_header("Content-Length", str(len(body)))',
    '    self.end_headers()',
    '    self.wfile.write(body)',
].join('\n');
const methodMerged = mergePythonMethodSnippet(httpHandlerSource, methodOnlyFix, { line: 3 });
assert.ok(methodMerged, 'a method-only response must merge into the existing HTTP handler');
assert.match(methodMerged, /class H\(BaseHTTPRequestHandler\):\n[\s\S]*\n {1}def do_POST\(self\):\n {5}try:/,
    'the new handler and its body must be indented at class and function scope');
assert.match(methodMerged, /\n {1}def _send_json\(self, code, obj\):\n {5}body = json\.dumps/,
    'the second method must be a sibling, even when the AI returned one leading space');
assert.match(methodMerged, /\nif __name__=="__main__":/,
    'the original server entry point must remain at module scope');
assert.doesNotMatch(methodMerged, /^def do_POST\(self\):/m,
    'the HTTP handler must not be moved to module scope');
console.log('pythonFixMerge: method-only AI patches attach to the handler class with valid scope');

const trustedHttpFix = buildPythonHttpInputFix(httpHandlerSource, 'malformed_request');
assert.ok(trustedHttpFix.includes('json.loads(raw_body)'));
assert.ok(trustedHttpFix.includes('max_body_bytes = 256 * 1024'));
assert.ok(!hasUnreliablePythonFix(trustedHttpFix));
const trustedMerged = mergePythonMethodSnippet(httpHandlerSource, trustedHttpFix, { line: 3 });
assert.ok(trustedMerged.includes('def do_POST(self):'));
assert.ok(trustedMerged.includes('def _send_json(self, code, obj):'));
assert.ok(trustedMerged.includes('self._send_json(415'));
assert.ok(hasUnreliablePythonFix('def do_POST(self):\n    json.loads(1) # dummy'));
console.log('pythonFixMerge: untrusted AI placeholders are rejected in favor of a bounded JSON handler');
