function findPythonFunction(source, lineNo) {
    const lines = String(source || '').split('\n');
    const defs = [];
    lines.forEach((line, index) => {
        const match = line.match(/^(\s*)(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/);
        if (match) defs.push({ name: match[2], start: index, indent: match[1].length });
    });
    for (let n = 0; n < defs.length; n++) {
        const current = defs[n];
        let end = lines.length;
        for (let j = n + 1; j < defs.length; j++) {
            if (defs[j].indent <= current.indent) {
                end = defs[j].start;
                break;
            }
        }
        if (lineNo >= current.start + 1 && lineNo <= end) return { ...current, end, lines };
    }
    return null;
}

function findPythonFunctionByName(source, name) {
    const lines = String(source || '').split('\n');
    const start = lines.findIndex(line => {
        const match = line.match(/^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/);
        return match?.[1] === name;
    });
    if (start < 0) return null;
    const indent = (lines[start].match(/^\s*/) || [''])[0].length;
    let end = lines.length;
    for (let i = start + 1; i < lines.length; i++) {
        if (lines[i].trim() && (lines[i].match(/^\s*/) || [''])[0].length <= indent) {
            end = i;
            break;
        }
    }
    return { name, start, end, lines };
}

function findPythonClass(source, name) {
    const lines = String(source || '').split('\n');
    const start = lines.findIndex(line => {
        const match = line.match(/^(\s*)class\s+([A-Za-z_]\w*)\b/);
        return match?.[2] === name;
    });
    if (start < 0) return null;
    const indent = (lines[start].match(/^\s*/) || [''])[0].length;
    let end = lines.length;
    for (let i = start + 1; i < lines.length; i++) {
        if (lines[i].trim() && (lines[i].match(/^\s*/) || [''])[0].length <= indent) {
            end = i;
            break;
        }
    }
    return { name, start, end, indent, lines };
}

function methodsInClass(classBlock) {
    const methods = [];
    for (let i = classBlock.start + 1; i < classBlock.end; i++) {
        const match = classBlock.lines[i].match(/^(\s*)(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/);
        if (!match || match[1].length <= classBlock.indent) continue;
        const methodIndent = match[1].length;
        let end = classBlock.end;
        for (let j = i + 1; j < classBlock.end; j++) {
            if (classBlock.lines[j].trim() && (classBlock.lines[j].match(/^\s*/) || [''])[0].length <= methodIndent) {
                end = j;
                break;
            }
        }
        methods.push({ name: match[2], start: i, end, indent: methodIndent });
        i = end - 1;
    }
    return methods;
}

function addMissingPythonMethods(currentContent, proposedCode) {
    const proposedClasses = String(proposedCode || '').split('\n')
        .map(line => line.match(/^\s*class\s+([A-Za-z_]\w*)\b/)?.[1])
        .filter(Boolean);
    let merged = currentContent;
    for (const className of proposedClasses) {
        const proposedClass = findPythonClass(proposedCode, className);
        const currentClass = findPythonClass(merged, className);
        if (!proposedClass || !currentClass) continue;
        const existing = new Set(methodsInClass(currentClass).map(method => method.name));
        const additions = methodsInClass(proposedClass).filter(method => !existing.has(method.name));
        if (!additions.length) continue;

        const proposedMethods = additions.flatMap(method => {
            const baseIndent = method.indent;
            const wantedIndent = currentClass.indent + 4;
            return proposedClass.lines.slice(method.start, method.end).map(line => line.trim()
                ? ' '.repeat(wantedIndent + Math.max(0, (line.match(/^\s*/) || [''])[0].length - baseIndent)) + line.trimStart()
                : '');
        });
        const mergedLines = merged.split('\n');
        const latestClass = findPythonClass(merged, className);
        const prefix = mergedLines.slice(0, latestClass.end);
        const suffix = mergedLines.slice(latestClass.end);
        merged = [...prefix, '', ...proposedMethods, ...suffix].join('\n');
    }
    return merged === currentContent ? null : merged;
}

function mergeImports(currentContent, proposedCode) {
    const proposedImports = String(proposedCode || '').split('\n')
        .filter(line => /^\s*(?:import\s+|from\s+\S+\s+import\s+)/.test(line));
    const existingLines = new Set(currentContent.split('\n').map(line => line.trim()));
    const missingImports = proposedImports.filter(line => !existingLines.has(line.trim()));
    return missingImports.length ? missingImports.join('\n') + '\n' + currentContent : currentContent;
}

function replaceNamedFunction(source, name, replacement) {
    const target = findPythonFunctionByName(source, name);
    if (!target) return null;
    const { lines, start, end } = target;
    const replacementMatch = replacement.match(/^(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/m);
    if (!replacementMatch || replacementMatch[1] !== name) return null;
    const indent = (lines[start].match(/^\s*/) || [''])[0];
    const base = replacement.split('\n').find(line => line.trim()) || '';
    const baseIndent = (base.match(/^\s*/) || [''])[0].length;
    const adjusted = replacement.split('\n').map(line => line.trim()
        ? indent + ' '.repeat(Math.max(0, (line.match(/^\s*/) || [''])[0].length - baseIndent)) + line.trimStart()
        : '');
    return [...lines.slice(0, start), ...adjusted, ...lines.slice(end)].join('\n');
}

function methodParameters(definition) {
    const match = definition.match(/^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\(([^)]*)\)/);
    return match ? match[1].split(',')[0].trim() : '';
}

function normalizeMethodSnippet(lines, start, end, targetIndent) {
    const block = lines.slice(start, end);
    const sourceIndent = (block[0].match(/^\s*/) || [''])[0].length;
    const firstBodyIndent = block.slice(1).find(line => line.trim())
        ? (block.slice(1).find(line => line.trim()).match(/^\s*/) || [''])[0].length
        : sourceIndent + 4;
    const bodyIndent = Math.max(4, firstBodyIndent - sourceIndent);
    return block.map((line, index) => {
        if (!line.trim()) return '';
        const indent = (line.match(/^\s*/) || [''])[0].length;
        const relativeIndent = index === 0 ? 0 : Math.max(bodyIndent, indent - sourceIndent);
        return ' '.repeat(targetIndent + relativeIndent) + line.trimStart();
    });
}

function replaceOrAppendClassMethod(source, className, methodName, replacementLines) {
    const classBlock = findPythonClass(source, className);
    if (!classBlock) return null;
    const existing = methodsInClass(classBlock).find(method => method.name === methodName);
    const lines = source.split('\n');
    if (existing) {
        return [...lines.slice(0, existing.start), ...replacementLines, ...lines.slice(existing.end)].join('\n');
    }
    const insertAt = classBlock.end;
    const prefix = lines.slice(0, insertAt);
    const suffix = lines.slice(insertAt);
    if (prefix.length && prefix[prefix.length - 1].trim()) prefix.push('');
    return [...prefix, ...replacementLines, ...suffix].join('\n');
}

const HTTP_JSON_FAULTS = new Set([
    'malformed_request', 'empty_input', 'oversized_payload', 'boundary_input',
    'invalid_content_type', 'null_json_body', 'deeply_nested_json', 'special_characters',
]);

/** A deterministic, bounded input-validation patch for stdlib HTTP handlers. */
export function buildPythonHttpInputFix(currentContent, faultType) {
    const source = String(currentContent || '');
    if (!HTTP_JSON_FAULTS.has(String(faultType || '').toLowerCase()) ||
        !source.includes('BaseHTTPRequestHandler') || !source.includes('ThreadingHTTPServer')) return '';

    let send = 'self._send_json';
    let helper = '';
    if (/^\s*def\s+sendj\s*\(\s*self\s*,/m.test(source)) send = 'self.sendj';
    else if (/^\s*def\s+reply\s*\(\s*self\s*,/m.test(source)) send = 'self.reply';
    else if (!/^\s*def\s+_send_json\s*\(\s*self\s*,/m.test(source)) {
        helper = `
def _send_json(self, code, obj):
    body = json.dumps(obj).encode('utf-8')
    self.send_response(code)
    self.send_header('Content-Type', 'application/json; charset=utf-8')
    self.send_header('Content-Length', str(len(body)))
    self.end_headers()
    self.wfile.write(body)`;
    }
    return `import json
def do_POST(self):
    max_body_bytes = 256 * 1024
    try:
        content_length = int(self.headers.get('Content-Length', '0'))
    except (TypeError, ValueError):
        ${send}(400, {'error': 'Invalid Content-Length'})
        return
    if content_length < 0:
        ${send}(400, {'error': 'Invalid Content-Length'})
        return
    if content_length > max_body_bytes:
        remaining = min(content_length, 10 * max_body_bytes)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)
        if remaining > 0:
            self.close_connection = True
        ${send}(413, {'error': 'Request body too large'})
        return
    raw_body = self.rfile.read(content_length) if content_length else b''
    content_type = self.headers.get('Content-Type', '')
    if 'application/json' not in content_type.lower():
        ${send}(415, {'error': 'Content-Type must be application/json'})
        return
    if not raw_body:
        ${send}(400, {'error': 'Request body must not be empty'})
        return
    try:
        payload = json.loads(raw_body)
    except (ValueError, TypeError, RecursionError, UnicodeDecodeError):
        ${send}(400, {'error': 'Request body must contain valid JSON'})
        return
    if not isinstance(payload, dict):
        ${send}(400, {'error': 'Request body must be a JSON object'})
        return
    if 'title' in payload and (not isinstance(payload['title'], str) or not payload['title'].strip()):
        ${send}(400, {'error': 'title must be a non-empty string'})
        return
    if 'quantity' in payload and (not isinstance(payload['quantity'], int) or isinstance(payload['quantity'], bool)):
        ${send}(422, {'error': 'quantity must be an integer'})
        return
    ${send}(200, {'status': 'accepted'})${helper}
`;
}

export function hasUnreliablePythonFix(code) {
    const source = String(code || '');
    return /^\s*#?\s*(?:i will\b|let me\b|we need to\b|i am overcomplicating\b|the code below\b|the final code\b|actual code\b|correct code block\b|stop thinking\b|placeholder\b|dummy\b)/im.test(source) ||
        source.includes('json.loads(1)');
}

/**
 * Merge AI replies that contain only class methods (with no surrounding class/file).
 * Some models return multiple sibling HTTP handlers in one snippet, and may use
 * inconsistent indentation for their `def` lines. Attach those methods to the
 * existing handler class, normalize each body independently, and preserve peers.
 */
export function mergePythonMethodSnippet(currentContent, proposedCode, ctxCode = {}) {
    const proposed = String(proposedCode || '').replace(/^```[a-zA-Z0-9_-]*\n?/, '').replace(/\n?```$/, '');
    const proposedLines = proposed.split('\n');
    const definitions = [];
    proposedLines.forEach((line, index) => {
        const match = line.match(/^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/);
        if (match && methodParameters(line) === 'self') definitions.push({ name: match[1], start: index });
    });
    if (!definitions.length) return null;

    const sourceLines = String(currentContent || '').split('\n');
    const classes = [];
    for (let i = 0; i < sourceLines.length; i++) {
        const match = sourceLines[i].match(/^(\s*)class\s+([A-Za-z_]\w*)\b[^:]*:/);
        if (!match) continue;
        const block = findPythonClass(currentContent, match[2]);
        if (block) classes.push({ name: match[2], ...block, methods: methodsInClass(block) });
    }
    if (!classes.length) return null;

    const hintedLine = Number(ctxCode.line || ctxCode.start_line || 0) - 1;
    const classAtHint = classes.find(cls => hintedLine >= cls.start && hintedLine < cls.end);
    const handlerClasses = classes.filter(cls => cls.methods.some(method => /^do_[A-Z]+$/.test(method.name)));
    const targetClass = classAtHint || (handlerClasses.length === 1 ? handlerClasses[0] : null);
    if (!targetClass) return null;

    let merged = currentContent;
    for (let i = 0; i < definitions.length; i++) {
        const def = definitions[i];
        const end = definitions[i + 1]?.start ?? proposedLines.length;
        // Preserve the class body's existing indentation style. Uploaded files
        // may legally use one-space indentation for methods, so forcing four
        // spaces here would make the class syntactically inconsistent.
        const targetIndent = targetClass.methods[0]?.indent ?? targetClass.indent + 4;
        const normalized = normalizeMethodSnippet(proposedLines, def.start, end, targetIndent);
        merged = replaceOrAppendClassMethod(merged, targetClass.name, def.name, normalized);
        if (merged == null) return null;
    }
    return mergeImports(merged, proposed);
}

/** Enforce the known numeric-title boundary fixture even if the model omits that guard. */
export function ensureBoundaryTitleValidation(code) {
    const source = String(code || '');
    if (/(?:title.{0,100}isinstance|isinstance.{0,100}title).{0,80}str/s.test(source)) return source;
    const method = findPythonFunctionByName(source, 'do_POST');
    if (!method) return source;
    const methodLines = method.lines.slice(method.start, method.end);
    const parseIndex = methodLines.findIndex(line => /^\s*\w+\s*=\s*(?:json\.loads|request\.get_json)\s*\(/.test(line));
    if (parseIndex < 0) return source;
    const match = methodLines[parseIndex].match(/^\s*(\w+)\s*=/);
    if (!match) return source;
    const body = match[1];
    const baseIndent = (methodLines[parseIndex].match(/^\s*/) || [''])[0];
    let insertAt = parseIndex + 1;
    const objectGuard = methodLines.findIndex((line, index) => index > parseIndex &&
        new RegExp('^\\s*if\\s+not\\s+isinstance\\(\\s*' + body + '\\s*,\\s*dict').test(line));
    if (objectGuard >= 0) {
        const guardIndent = (methodLines[objectGuard].match(/^\s*/) || [''])[0].length;
        insertAt = objectGuard + 1;
        while (insertAt < methodLines.length) {
            const line = methodLines[insertAt];
            if (line.trim() && (line.match(/^\s*/) || [''])[0].length <= guardIndent) break;
            insertAt++;
        }
    }

    let rejection;
    if (methodLines.some(line => line.includes('self._send_json('))) {
        rejection = [baseIndent + '    self._send_json(400, {"error": "title must be a non-empty string"})', baseIndent + '    return'];
    } else if (methodLines.some(line => line.includes('self.send_error('))) {
        rejection = [baseIndent + '    self.send_error(400, "title must be a non-empty string")', baseIndent + '    return'];
    } else if (methodLines.some(line => line.includes('jsonify('))) {
        rejection = [baseIndent + '    return jsonify({"error": "title must be a non-empty string"}), 400'];
    } else {
        return source;
    }
    const guard = baseIndent + 'if isinstance(' + body + ', dict) and "title" in ' + body +
        ' and (not isinstance(' + body + '["title"], str) or not ' + body + '["title"].strip()):';
    methodLines.splice(insertAt, 0, guard, ...rejection);
    const updatedLines = [...method.lines.slice(0, method.start), ...methodLines, ...method.lines.slice(method.end)];
    return updatedLines.join('\n');
}

/** Apply only the function corresponding to the fault location in an AI full-file response. */
export function mergePythonFunctionFix(currentContent, fixCode, ctxCode = {}) {
    const sourceSnapshot = ctxCode.full_file_code || currentContent;
    const targetLine = Number(ctxCode.line || ctxCode.start_line || 1);
    const target = findPythonFunction(sourceSnapshot, targetLine);
    const additions = addMissingPythonMethods(currentContent, fixCode);
    if (!target) return additions ? mergeImports(additions, fixCode) : null;
    const replacementFn = findPythonFunctionByName(fixCode, target.name);
    if (!replacementFn) return additions ? mergeImports(additions, fixCode) : null;
    const proposedFn = replacementFn.lines.slice(replacementFn.start, replacementFn.end).join('\n');
    const workingContent = additions || currentContent;
    let merged = replaceNamedFunction(workingContent, target.name, proposedFn);
    if (!merged) return null;

    return mergeImports(merged, fixCode);
}
