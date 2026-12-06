def create_prompt(fault_data):

    fault = fault_data.get("fault", "UNKNOWN")
    service = fault_data.get("service", "Unknown Service")
    endpoint = fault_data.get("endpoint", "Not specified")
    error_message = fault_data.get("error_message", "Not specified")
    file = fault_data.get("file", "Not specified")
    line = fault_data.get("line", "Not specified")
    current_code = fault_data.get("current_code", "")
    full_file_code = fault_data.get("full_file_code", "")
    details = fault_data.get("details", "No additional details")
    observed_result = fault_data.get("observed_result", {})
    test_input = fault_data.get("test_input")
    timestamp = fault_data.get("timestamp", "Not available")

    if not current_code:
        current_code = "No source code was provided."

    full_file_section = ""
    if full_file_code and str(full_file_code).strip():
        full_file_section = f"""
Full Source File ({file}):
--------------------------
```
{full_file_code[:12000]}
```
"""

    return f"""
You are an AI Fault Analysis Tutor in a Chaos Engineering project.

A real application fault has been detected.

FAULT INFORMATION
-----------------

Fault Type:
{fault}

Service:
{service}

Endpoint:
{endpoint}

Error Message:
{error_message}

File:
{file}

Line:
{line}

Current / Problematic Code:
{current_code}
{full_file_section}
Additional Details:
{details}

Observed Test Result (actual baseline/probe evidence):
{observed_result}

Exact Injected Request Body (when provided):
{test_input if test_input is not None else "Not applicable"}

Timestamp:
{timestamp}


YOUR TASK
---------

Analyze the supplied fault, explain the root cause, and produce the dynamic resilient fix.

CRITICAL INSTRUCTIONS FOR SOLVED CODE:
1. PRESERVE THE EXACT FRAMEWORK & ARCHITECTURE OF THE SOURCE FILE:
   - If the file uses Python standard library `http.server` with `BaseHTTPRequestHandler`, keep `BaseHTTPRequestHandler`! Do NOT rewrite into Flask or FastAPI.
   - If the file uses `Flask`, keep `Flask`!
   - If the file uses `FastAPI` or `Express`, keep `FastAPI` or `Express`.
   - Never switch frameworks.
2. DYNAMIC PORT BINDING:
   - The test harness binds to dynamic ports using the `PORT` environment variable.
   - For Python: Always read the port dynamically using `PORT = int(os.environ.get("PORT", "8000"))` (or `port = int(os.environ.get('PORT', 8080))`).
   - If server startup is included or modified, it MUST bind to this dynamic port so chaos test runners can reach the server without getting TARGET_UNREACHABLE.
3. PRECISE, NON-DESTRUCTIVE PATCH:
   - Return only a complete replacement for the smallest relevant function/method in `replacement_code`; never return the whole file or server entry point.
   - Preserve the current function's existing behavior and every validation/recovery guard already present in the supplied source. Add the new handling without removing earlier fixes.
   - Keep the exact framework, function name, imports, routes, and dynamic PORT behavior. Do not invent a different architecture.
   - The code must be syntactically valid for insertion at the function's current scope. Do NOT wrap it in markdown fences.
   - Maintain uniform, syntactically valid 4-space indentation across all lines. NEVER leave outer indentation unmatched.
   - A function replacement (e.g. `def do_POST(self): ...` or `@app.route(...) def handle_request(): ...`) must start at indentation 0 with uniform internal indentation; the editor will merge it into the existing file.
4. THOROUGH RESILIENCE & INPUT VALIDATION:
   - For Malformed JSON / Empty Input / Invalid Content-Type / Null Body:
     Validate headers (e.g. Content-Type: application/json), check that the body exists and is not empty before parsing, validate schema and required fields, and explicitly return a clean HTTP 400 (or 415/422) with a descriptive JSON error message.
   - For Boundary Input / Unexpected Types:
     Add input schema validation, type checks (including verifying `title` is a non-empty string when present), and return HTTP 400 before route-specific side effects. The boundary test sends `{{"title":12345,"unexpected_field":[1,2,3,...]}}`; this exact request must be handled as a 400, not a 503 or dropped connection.
   - For Target Unreachable / Server Startup:
     Ensure proper dynamic port binding from `PORT` environment variable and resolve any syntax or import errors.
   - For API Timeout / Slow Response:
     Use the observed probe evidence to locate the slow server-side handler. Optimize that operation; only add an outbound timeout when the supplied code actually makes an outbound call. Do not add retries or dependencies without evidence.
   - For Database Connection Failure / Connection Refused:
     Add connection retry logic, verify pool health, and return a clean HTTP 503 Service Unavailable instead of crashing.
5. In `why_replacement_works`, clearly explain how this specific solved code fixes the actual issue without just suppressing errors.
6. In `why_it_failed`, explain the exact technical reason the original code failed under this chaos condition.
7. Give clear, actionable `recovery_steps` and `prevention` guidance.

Return ONLY valid JSON.

Use exactly these fields:

{{
    "fault": "",
    "severity": "",
    "error_location": "",
    "problem": "",
    "problematic_code": "",
    "why_it_failed": "",
    "replacement_code": "",
    "why_replacement_works": "",
    "recovery_steps": [],
    "prevention": ""
}}

Fault-specific guidance:

API_TIMEOUT / SLOW_RESPONSE:
Use observed probe evidence to identify the slow operation. The test probes the app's own GET endpoints with a bounded client timeout; optimize the server-side handler. Add an outbound dependency timeout only when the source actually makes that call. Do not invent retries or dependencies.

DATABASE_CONNECTION_FAILURE / CONNECTION_REFUSED:
Explain database connection failure, reconnect retries, and HTTP 503 handling.

HTTP_429 / REQUEST_BURST:
Explain rate limiting, concurrency semaphores, and HTTP 429 response formatting.
"""
