"""Minimal LLM client (REST, no SDK) for the Policy Specialist.

Gemini and Ollama are both plain HTTP APIs, so we need only `requests`.
The CrewAI agents use CrewAI's own LLM wrapper (see agents/crew.py).
"""
from __future__ import annotations

import json
import re

import requests

from .config import Settings, get_settings


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, provider: str, model: str, api_key: str = "",
                 ollama_url: str = "http://localhost:11434", timeout: int = 60):
        self.provider, self.model, self.api_key = provider, model, api_key
        self.ollama_url, self.timeout = ollama_url.rstrip("/"), timeout

    def generate(self, system: str, prompt: str, temperature: float = 0.0) -> str:
        try:
            if self.provider == "gemini":
                return self._gemini(system, prompt, temperature)
            if self.provider == "ollama":
                return self._ollama(system, prompt, temperature)
        except requests.RequestException as e:
            raise LLMError(f"{self.provider} request failed: {e}") from e
        raise LLMError(f"Unknown LLM provider: {self.provider}")

    def _gemini(self, system, prompt, temperature) -> str:
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature}}
        r = requests.post(url, json=body, headers={"x-goog-api-key": self.api_key},
                          timeout=self.timeout)
        if r.status_code != 200:
            raise LLMError(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
        try:
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected Gemini response: {r.text[:200]}") from e

    def _ollama(self, system, prompt, temperature) -> str:
        body = {"model": self.model, "stream": False, "options": {"temperature": temperature},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        r = requests.post(f"{self.ollama_url}/api/chat", json=body, timeout=self.timeout)
        if r.status_code != 200:
            raise LLMError(f"Ollama HTTP {r.status_code}: {r.text[:200]}")
        return r.json()["message"]["content"]


def llm_from_settings(s: Settings | None = None) -> LLMClient | None:
    """None in offline mode -> callers fall back to rule-based behaviour."""
    s = s or get_settings()
    if s.llm_provider in ("none", ""):
        return None
    return LLMClient(s.llm_provider, s.llm_model, s.gemini_api_key, s.ollama_url)


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of an LLM reply (handles ```json fences and chatter)."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON object")
