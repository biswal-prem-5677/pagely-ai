"""LLM providers behind one tiny interface: generate_json(system, prompt) -> dict | None.

Providers: Gemini (google-genai), any OpenAI-compatible server (Groq/OpenRouter/Ollama/...),
or none (the app then runs in deterministic *offline extractive* mode)."""
from __future__ import annotations

import json
import logging
import re
import time
from functools import lru_cache

from .config import settings

log = logging.getLogger("pagely.llm")


class LLMError(Exception):
    pass


PERMANENT_CODES = (400, 401, 403, 404)


def _status_code(e: Exception) -> int | None:
    code = getattr(e, "code", None)
    if not isinstance(code, int):
        code = getattr(getattr(e, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def is_permanent(e: Exception) -> bool:
    """Errors that retrying cannot fix (bad key, unknown model, malformed request)."""
    code = _status_code(e)
    if code is not None:
        return code in PERMANENT_CODES
    msg = str(e).lower()
    return any(m in msg for m in ("api key not valid", "permission_denied", "unauthenticated", "not_found", "invalid_argument"))


def friendly_error(e: Exception, provider: str, model: str, key_var: str, model_var: str) -> str:
    code, msg = _status_code(e), str(e)
    low = msg.lower()
    if code in (401, 403) or "api key" in low or "permission_denied" in low or "unauthenticated" in low:
        return f"{provider}: the API key was rejected – check {key_var}."
    if code == 404 or "not_found" in low or "not found" in low:
        return f"{provider}: model '{model}' was not found – set {model_var} to a model your key can use (model names change over time)."
    if code == 429 or "quota" in low or "rate" in low and "limit" in low:
        return f"{provider}: rate limit or quota reached – wait a moment or check your plan."
    if code == 400 or "invalid_argument" in low:
        return f"{provider}: the request was rejected ({msg[:160]})."
    return f"{provider}: request failed ({msg[:160]})."


def test_connection(llm: "BaseLLM") -> dict:
    """One tiny request to prove the key, model and network work. Never raises."""
    import time as _t

    if not llm.available:
        return {"ok": False, "message": "No LLM is configured: set GEMINI_API_KEY (or OPENAI_BASE_URL and OPENAI_MODEL).", "latency_ms": None, "model": None}
    t0 = _t.time()
    try:
        r = llm.generate_json("Reply with JSON only.", 'Return exactly {"ok": true}')
        ok = isinstance(r, dict)
        return {"ok": ok, "message": "Connected." if ok else "The model answered, but not with JSON.", "latency_ms": int((_t.time() - t0) * 1000), "model": llm.name}
    except Exception as e:
        return {"ok": False, "message": str(e), "latency_ms": int((_t.time() - t0) * 1000), "model": llm.name}


def parse_json(text: str) -> dict:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class BaseLLM:
    name = "none"
    available = False

    def generate_json(self, system: str, prompt: str) -> dict:
        raise LLMError("No LLM configured")

    def generate_text(self, system: str, prompt: str) -> str:
        raise LLMError("No LLM configured")


class GeminiLLM(BaseLLM):
    available = True

    def __init__(self, api_key: str, model: str):
        from google import genai

        self._genai = genai
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.name = f"gemini:{model}"

    def _call(self, system: str, prompt: str, as_json: bool) -> str:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            response_mime_type="application/json" if as_json else "text/plain",
        )
        last: Exception | None = None
        for attempt in range(3):
            try:
                r = self.client.models.generate_content(model=self.model, contents=prompt, config=cfg)
                return r.text or ""
            except Exception as e:
                last = e
                if is_permanent(e):  # a wrong key or model name will not fix itself: fail fast with a useful message
                    break
                time.sleep(1.0 * (attempt + 1))
        raise LLMError(friendly_error(last, "Gemini", self.model, "GEMINI_API_KEY", "GEMINI_MODEL"))

    def generate_json(self, system: str, prompt: str) -> dict:
        try:
            return parse_json(self._call(system, prompt, True))
        except json.JSONDecodeError as e:
            raise LLMError(f"Model returned invalid JSON: {e}") from e

    def generate_text(self, system: str, prompt: str) -> str:
        return self._call(system, prompt, False)


class OpenAICompatLLM(BaseLLM):
    available = True

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url, self.api_key, self.model = base_url, api_key, model
        self.name = f"openai-compat:{model}"

    def _call(self, system: str, prompt: str, as_json: bool) -> str:
        import requests

        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if as_json:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        last = None
        for attempt in range(3):
            try:
                r = requests.post(f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=90)
                if r.status_code == 400 and as_json and "response_format" in body:
                    body.pop("response_format")  # server without JSON mode
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except Exception as e:
                last = e
                if is_permanent(e):
                    break
                time.sleep(1.0 * (attempt + 1))
        raise LLMError(friendly_error(last, "LLM server", self.model, "OPENAI_API_KEY", "OPENAI_MODEL"))

    def generate_json(self, system: str, prompt: str) -> dict:
        try:
            return parse_json(self._call(system, prompt, True))
        except json.JSONDecodeError as e:
            raise LLMError(f"Model returned invalid JSON: {e}") from e

    def generate_text(self, system: str, prompt: str) -> str:
        return self._call(system, prompt, False)


@lru_cache(maxsize=1)
def get_llm() -> BaseLLM:
    s = settings()
    p = s.llm_provider
    try:
        if p in ("gemini", "auto") and s.gemini_api_key:
            return GeminiLLM(s.gemini_api_key, s.gemini_model)
        if p in ("openai_compat", "openai", "auto") and s.openai_base_url and s.openai_model:
            return OpenAICompatLLM(s.openai_base_url, s.openai_api_key, s.openai_model)
    except Exception as e:
        log.warning("LLM init failed, running offline: %s", e)
    return BaseLLM()


def reset_llm_cache() -> None:
    get_llm.cache_clear()
