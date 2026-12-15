"""Explicit OpenAI Responses API adapter; no retries, no automatic paid fallback."""
from __future__ import annotations

import requests
from core.safety_policy import safe_response_for_prompt


class OpenAIChatClient:
    endpoint = "https://api.openai.com/v1/responses"

    def __init__(self, api_key: str, *, timeout: float = 60.0) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("OpenAI API key is required")
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("Timeout must be positive")
        self._api_key = api_key.strip()
        self.timeout = timeout
        self.last_model_used = None

    def chat(self, model: str, system: str, prompt: str, *, temperature: float = 0.2) -> str:
        del temperature
        self.last_model_used = None
        safe = safe_response_for_prompt(prompt)
        if safe is not None:
            return safe
        if not isinstance(model, str) or not model.strip():
            raise ValueError("OpenAI model is required")
        if not isinstance(system, str) or not isinstance(prompt, str):
            raise ValueError("System and prompt must be strings")
        try:
            response = requests.post(
                self.endpoint,
                headers={"Authorization": "Bearer " + self._api_key},
                json={"model": model, "instructions": system[:24000],
                      "input": prompt[-64000:], "store": False,
                      "max_output_tokens": 1500},
                timeout=self.timeout, allow_redirects=False,
            )
        except requests.RequestException:
            error = RuntimeError("OpenAI network request failed")
            error.failure_kind = "network"
            raise error from None
        if response.status_code != 200:
            error = RuntimeError("OpenAI request rejected")
            error.status_code = response.status_code
            raise error
        try:
            result = response.json()
            if result.get("status") != "completed":
                raise ValueError("Incomplete response")
            parts = [part["text"] for item in result["output"]
                     if item.get("type") == "message"
                     for part in item.get("content", [])
                     if part.get("type") == "output_text" and isinstance(part.get("text"), str)]
            answer = "\n".join(parts).strip()
            if not answer:
                raise ValueError("No answer")
        except (ValueError, TypeError, KeyError, AttributeError):
            error = RuntimeError("OpenAI returned no complete usable answer")
            error.failure_kind = "response"
            raise error from None
        self.last_model_used = result.get("model") if isinstance(result.get("model"), str) else model
        return answer
