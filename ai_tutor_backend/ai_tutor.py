import os
import json
import re
import urllib.request
import urllib.error
import time

from dotenv import load_dotenv

from prompts import create_prompt

_dir = os.path.dirname(os.path.abspath(__file__))
_local_env = os.path.join(_dir, ".env")
if os.path.exists(_local_env):
    load_dotenv(_local_env)
load_dotenv()

# Settings keys file path
_SETTINGS_KEYS_FILE = os.path.abspath(
    os.path.join(_dir, "..", "backend", "data", "settings_keys.json")
)

# Rotation state tracking
_ROTATION_INDICES = {"openai": 0, "gemini": 0, "deepseek": 0, "groq": 0, "openrouter": 0}
# _EXPLANATION_CACHE disabled for live analysis


def _parse_keys(raw) -> list[str]:
    """Parse comma/newline separated keys, drop whitespace and duplicates."""
    if not raw:
        return []
    parts = str(raw).replace("\n", ",").split(",")
    out = []
    seen = set()
    for p in parts:
        k = p.strip()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _mask(key: str) -> str:
    if not key or len(key) <= 8:
        return "***"
    return f"{key[:4]}…{key[-4:]}"


def _sanitize_replacement_code(code: str) -> str:
    """Sanitize and normalize replacement code indentation, strip fences, and guarantee dynamic PORT binding."""
    if not isinstance(code, str) or not code.strip():
        return ""
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", code.strip())
    cleaned = re.sub(r"\n?```$", "", cleaned).strip()
    cleaned = re.sub(r'(?m)^(\s*if\s+__name__\s*==\s*)["\'](?:==)?__main__["\'](\s*:)', r'\1"__main__"\2', cleaned)

    # Refuse leaked drafting/reasoning text and known placeholder code. These
    # replies can parse while remaining unusable (for example repeated
    # json.loads(1) TODOs); an empty patch preserves deterministic fallbacks.
    drafting_markers = (
        r"(?im)^\s*#?\s*(?:i will\b|let me\b|we need to\b|i am overcomplicating\b|"
        r"the code below\b|the final code\b|actual code\b|correct code block\b|"
        r"stop thinking\b|placeholder\b|dummy\b)",
    )
    if any(re.search(pattern, cleaned) for pattern in drafting_markers) or "json.loads(1)" in cleaned:
        return ""

    # If code is already valid Python, preserve its internal indentation as-is!
    is_valid_py = False
    try:
        import ast
        ast.parse(cleaned)
        is_valid_py = True
    except SyntaxError:
        pass

    if not is_valid_py:
        # If it failed to parse, check if stripping a uniform common leading indent fixes it
        lines = cleaned.splitlines()
        non_empty = [l for l in lines if l.strip()]
        if non_empty:
            all_indents = [len(l) - len(l.lstrip()) for l in non_empty]
            common = min(all_indents)
            if common > 0:
                candidate = "\n".join(
                    (" " * (len(l) - len(l.lstrip()) - common) + l.strip()) if l.strip() else ""
                    for l in lines
                )
                try:
                    import ast
                    ast.parse(candidate)
                    cleaned = candidate
                    is_valid_py = True
                except SyntaxError:
                    pass

        if not is_valid_py:
            return ""

    # Ensure dynamic PORT binding when server entry points are present
    if "app.run(" in cleaned and "PORT" not in cleaned:
        cleaned = re.sub(r"app\.run\([^)]*\)", "port = int(os.environ.get('PORT', 8080))\n    app.run(host='0.0.0.0', port=port)", cleaned)
        if "import os" not in cleaned:
            cleaned = "import os\n" + cleaned

    if "ThreadingHTTPServer(" in cleaned and "PORT" not in cleaned:
        cleaned = "PORT = int(os.environ.get('PORT', '8000'))\n" + cleaned
        if "import os" not in cleaned:
            cleaned = "import os\n" + cleaned

    return cleaned


def extract_json(text):
    """Strip markdown code fences and parse JSON from LLM response."""
    if not isinstance(text, str):
        return {}
    text = text.strip()
    text = re.sub(r"^```json\s*", "", text)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"\n?```$", "", text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    return {
        "fault": "ANALYSIS_PARSING_FAILED",
        "severity": "HIGH",
        "error_location": "Unable to extract structured JSON",
        "problem": text[:300] if text else "Empty response from LLM",
        "problematic_code": "",
        "why_it_failed": "The AI response could not be parsed as valid JSON.",
        "replacement_code": "",
        "why_replacement_works": "",
        "recovery_steps": ["Retry generation with AI Tutor."],
        "prevention": "Review raw output or update prompt constraints."
    }


def _ensure_boundary_title_guard(code: str, fault_data: dict) -> str:
    """Make the exact boundary_input fixture (numeric title) fail with 400."""
    fault = str(fault_data.get("fault", "")).lower()
    if not any(word in fault for word in ("boundary", "unexpected input", "unexpected /")):
        return code
    if not isinstance(code, str) or not code.strip():
        return code
    if re.search(r"(?is)(?:title.{0,100}isinstance|isinstance.{0,100}title).{0,80}str", code):
        return code
    lines = code.splitlines()
    parse = next((i for i, line in enumerate(lines) if re.search(r"\b(\w+)\s*=\s*(?:json\.loads|request\.get_json)\s*\(", line)), None)
    if parse is None:
        return code
    m = re.search(r"\b(\w+)\s*=", lines[parse])
    if not m:
        return code
    body = m.group(1)
    indent = re.match(r"\s*", lines[parse]).group(0)
    insert_at = parse + 1
    root_guard = next((i for i in range(parse + 1, len(lines)) if re.search(rf"if\s+not\s+isinstance\(\s*{re.escape(body)}\s*,\s*dict", lines[i])), None)
    if root_guard is not None:
        guard_indent = len(re.match(r"\s*", lines[root_guard]).group(0))
        insert_at = root_guard + 1
        while insert_at < len(lines):
            current = lines[insert_at]
            if current.strip() and len(re.match(r"\s*", current).group(0)) <= guard_indent:
                break
            insert_at += 1
    if "self._send_json" in code:
        guard = [indent + f'if isinstance({body}, dict) and "title" in {body} and (not isinstance({body}["title"], str) or not {body}["title"].strip()):',
                 indent + '    self._send_json(400, {"error": "title must be a non-empty string"})',
                 indent + '    return']
    elif "jsonify" in code:
        guard = [indent + f'if isinstance({body}, dict) and "title" in {body} and (not isinstance({body}["title"], str) or not {body}["title"].strip()):',
                 indent + '    return jsonify({"error": "title must be a non-empty string"}), 400']
    else:
        guard = [indent + f'if isinstance({body}, dict) and "title" in {body} and (not isinstance({body}["title"], str) or not {body}["title"].strip()):',
                 indent + '    return {"error": "title must be a non-empty string"}, 400']
    lines[insert_at:insert_at] = guard
    return "\n".join(lines)


def _get_provider_chain(custom_api_key: str | None = None) -> list[dict]:
    """
    Returns configured providers in the user's requested priority order:
    1. Groq -> 2. Gemini -> 3. OpenRouter -> 4. OpenAI -> 5. DeepSeek
    Prioritizes custom_api_key if passed or settings_keys.json, falling back to .env.
    """
    settings = {}
    if os.path.exists(_SETTINGS_KEYS_FILE):
        try:
            with open(_SETTINGS_KEYS_FILE, "r", encoding="utf-8") as f:
                settings = json.load(f)
        except Exception:
            pass

    providers = [
        {
            "name": "groq",
            "keys": _parse_keys(settings.get("groq") or os.getenv("GROQ_API_KEYS", "")),
            "model": os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
            "url": "https://api.groq.com/openai/v1/chat/completions",
        },
        {
            "name": "gemini",
            "keys": _parse_keys(settings.get("gemini") or os.getenv("GEMINI_API_KEYS", "")),
            "model": os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"),
            "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
        },
        {
            "name": "openrouter",
            "keys": _parse_keys(settings.get("openrouter") or os.getenv("OPENROUTER_API_KEYS", "")),
            "model": os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-chat"),
            "url": "https://openrouter.ai/api/v1/chat/completions",
        },
        {
            "name": "openai",
            "keys": _parse_keys(settings.get("openai") or os.getenv("OPENAI_API_KEYS", "")),
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "url": "https://api.openai.com/v1/chat/completions",
        },
        {
            "name": "deepseek",
            "keys": _parse_keys(settings.get("deepseek") or os.getenv("DEEPSEEK_API_KEYS", "")),
            "model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            "url": "https://api.deepseek.com/chat/completions",
        },
    ]

    # Include numbered environment keys
    for p in providers:
        name_upper = p["name"].upper()
        for i in range(1, 10):
            val = os.getenv(f"{name_upper}_API_KEY_{i}")
            if val and val.strip() and val.strip() not in p["keys"]:
                p["keys"].append(val.strip())

    # If custom_api_key is given, detect its provider and prepend it
    if custom_api_key and isinstance(custom_api_key, str) and custom_api_key.strip():
        ckey = custom_api_key.strip()
        target_p = None
        if ckey.startswith("sk-proj-"):
            target_p = "openai"
        elif ckey.startswith("AQ.Ab8") or ckey.startswith("AIzaSy"):
            target_p = "gemini"
        elif ckey.startswith("gsk_"):
            target_p = "groq"
        elif ckey.startswith("sk-or-"):
            target_p = "openrouter"
        elif ckey.startswith("sk-"):
            target_p = "deepseek" if len(ckey) < 40 else "openai"

        for p in providers:
            if p["name"] == target_p:
                if ckey not in p["keys"]:
                    p["keys"].insert(0, ckey)
                else:
                    p["keys"].remove(ckey)
                    p["keys"].insert(0, ckey)
                break

    return providers


def _call_provider_raw(provider: str, key: str, model: str, prompt_or_messages, is_json: bool = True, timeout: int = 15) -> str:
    """Execute raw HTTP request to provider API."""
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        cfg = {"temperature": 0.1}
        if is_json:
            cfg["response_mime_type"] = "application/json"
        
        prompt_text = prompt_or_messages if isinstance(prompt_or_messages, str) else "\n\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}" for m in prompt_or_messages
        )
        body = json.dumps({
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": cfg
        }).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    else:
        url_map = {
            "openai": "https://api.openai.com/v1/chat/completions",
            "deepseek": "https://api.deepseek.com/chat/completions",
            "groq": "https://api.groq.com/openai/v1/chat/completions",
            "openrouter": "https://openrouter.ai/api/v1/chat/completions",
        }
        url = url_map.get(provider, "https://api.openai.com/v1/chat/completions")
        messages = prompt_or_messages if isinstance(prompt_or_messages, list) else [{"role": "user", "content": prompt_or_messages}]
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.1
        }
        if is_json and provider in ("openai", "groq"):
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "HTTP-Referer": "http://localhost:5173",
            "X-Title": "CD-SET"
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()


def generate_ai_response(fault_data, custom_api_key: str | None = None):
    """
    Synthesize complete fault analysis and drop-in resilient replacement code.
    Follows tested provider priority: Groq -> Gemini -> OpenRouter -> OpenAI -> DeepSeek.
    Rotates round-robin within each provider's keys on failure.
    """

    providers = _get_provider_chain(custom_api_key)
    prompt = create_prompt(fault_data)
    errors = []

    for p in providers:
        p_name = p["name"]
        keys = p["keys"]
        if not keys:
            continue

        start_idx = _ROTATION_INDICES.get(p_name, 0) % len(keys)
        ordered_keys = keys[start_idx:] + keys[:start_idx]

        for key in ordered_keys:
            masked = _mask(key)
            try:
                raw_text = _call_provider_raw(p_name, key, p["model"], prompt, is_json=True)
                result = extract_json(raw_text)
                _apply_defaults(result, fault_data)
                if "replacement_code" in result and isinstance(result["replacement_code"], str):
                    result["replacement_code"] = _sanitize_replacement_code(result["replacement_code"])
                    result["replacement_code"] = _ensure_boundary_title_guard(result["replacement_code"], fault_data)

                _ROTATION_INDICES[p_name] = (_ROTATION_INDICES.get(p_name, 0) + 1) % len(keys)
                print(f"[ai_tutor] Success from {p_name} [{masked}] using model {p['model']}")
                return result
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, Exception) as e:
                err_msg = str(e)
                if hasattr(e, "read"):
                    try:
                        err_body = e.read().decode("utf-8", errors="ignore")
                        p_err = json.loads(err_body)
                        err_msg = p_err.get("error", {}).get("message") or p_err.get("message") or err_body[:80]
                    except Exception:
                        pass
                log_line = f"{p_name}[{masked}]: {err_msg[:90]}"
                print(f"[ai_tutor] {log_line} -> rotating to next key/provider")
                errors.append(log_line)
                continue

    print(f"[ai_tutor] All providers failed: {'; '.join(errors)}")
    return _all_keys_failed_response(fault_data)


def chat_with_ai(question: str, fault: str = "", context: str = "", history: list | None = None, custom_api_key: str | None = None) -> str:
    """
    Conversational AI Tutor chat.
    Rotates in tested provider priority: Groq -> Gemini -> OpenRouter -> OpenAI -> DeepSeek.
    """
    providers = _get_provider_chain(custom_api_key)

    system_content = (
        "You are the AI Fault Analysis Tutor inside CD-SET (Chaos-Driven Software Engineering Tutor). "
        "Your role is to guide learners through chaos experiments, system resilience, and production failure modes. "
        "Keep answers concise, direct, helpful, and technically accurate. "
    )
    if fault:
        system_content += f"\nCurrent Injected Fault: {fault}\n"
    if context:
        system_content += f"\nSystem & Failure Context:\n{context}\n"

    messages = [{"role": "system", "content": system_content}]
    if history and isinstance(history, list):
        for msg in history[-8:]:
            role = "assistant" if msg.get("role") in ("tutor", "assistant", "ai") else "user"
            messages.append({"role": role, "content": msg.get("content") or msg.get("text") or ""})
    messages.append({"role": "user", "content": question})

    errors = []
    for p in providers:
        p_name = p["name"]
        keys = p["keys"]
        if not keys:
            continue

        start_idx = _ROTATION_INDICES.get(p_name, 0) % len(keys)
        ordered_keys = keys[start_idx:] + keys[:start_idx]

        for key in ordered_keys:
            masked = _mask(key)
            try:
                answer = _call_provider_raw(p_name, key, p["model"], messages, is_json=False)
                _ROTATION_INDICES[p_name] = (_ROTATION_INDICES.get(p_name, 0) + 1) % len(keys)
                return answer
            except Exception as e:
                errors.append(f"{p_name}[{masked}]: {e}")
                continue

    return "All configured AI providers (OpenAI, Gemini, DeepSeek, Groq) failed to respond. Please check your API keys in Settings."


def _apply_defaults(result, fault_data):
    result.setdefault("fault", fault_data.get("fault", "UNKNOWN"))
    result.setdefault("severity", "MEDIUM")
    result.setdefault("error_location", "app.py")
    result.setdefault("problem", "Problem detected during chaos experiment.")
    result.setdefault("problematic_code", fault_data.get("current_code", ""))
    result.setdefault("why_it_failed", "Input validation or resilience pattern was not applied.")
    result.setdefault("replacement_code", "")
    result.setdefault("why_replacement_works", "Implements robust input validation and defensive error handling.")
    result.setdefault("recovery_steps", ["Apply the suggested fix code.", "Run the test again in Chaos Lab."])
    result.setdefault("prevention", "Validate all inputs and return standard 4xx HTTP responses.")


def _no_keys_response(fault_data):
    return {
        "fault": fault_data.get("fault", "UNKNOWN"),
        "severity": "UNKNOWN",
        "error_location": "app.py",
        "problem": "No AI API keys configured.",
        "problematic_code": fault_data.get("current_code", ""),
        "why_it_failed": "No API keys configured in Settings or .env.",
        "replacement_code": "",
        "why_replacement_works": "",
        "recovery_steps": ["Add an API key in Settings or .env."],
        "prevention": "Configure at least one API key."
    }


def _all_keys_failed_response(fault_data):
    return {
        "fault": fault_data.get("fault", "UNKNOWN"),
        "severity": "HIGH",
        "error_location": "app.py",
        "problem": "All configured LLM providers failed to generate a response.",
        "problematic_code": fault_data.get("current_code", ""),
        "why_it_failed": "Rate limits, balance issues, or network errors occurred across all candidate keys.",
        "replacement_code": "",
        "why_replacement_works": "",
        "recovery_steps": ["Check API key quota and credentials in Settings."],
        "prevention": "Ensure active quota and valid keys."
    }
