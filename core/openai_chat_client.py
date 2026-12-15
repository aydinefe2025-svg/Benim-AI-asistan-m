"""Explicit OpenAI Responses API adapter; no retries, no automatic paid fallback."""
from __future__ import annotations

import json
import http.client
import urllib.error
import urllib.request
from core.safety_policy import safe_response_for_prompt


class _RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request, *, timeout):
    return urllib.request.build_opener(_RejectRedirect()).open(request, timeout=timeout)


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
        payload = {"model": model, "instructions": system[:24000],
                   "input": prompt[-64000:], "store": False,
                   "max_output_tokens": 8192}
        if model.startswith("gpt-6"):
            payload["reasoning"] = {"effort": "low"}
        request = urllib.request.Request(
            self.endpoint, data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._api_key,
                     "Content-Type": "application/json"}, method="POST")
        try:
            with _open(request, timeout=self.timeout) as response:
                if response.status != 200:
                    raise urllib.error.HTTPError(self.endpoint, response.status, "", None, None)
                raw = response.read(1048577)
        except urllib.error.HTTPError as exc:
            error = RuntimeError("OpenAI request rejected")
            error.status_code = exc.code
            raise error from None
        except (OSError, http.client.HTTPException):
            error = RuntimeError("OpenAI network request failed")
            error.failure_kind = "network"
            raise error from None
        try:
            if len(raw) > 1048576:
                raise ValueError("Response exceeds limit")
            result = json.loads(raw.decode("utf-8"))
            if result.get("status") != "completed":
                details = result.get("incomplete_details")
                reason = details.get("reason") if isinstance(details, dict) else None
                error = RuntimeError("OpenAI returned an incomplete response")
                error.failure_kind = "response"
                if reason == "max_output_tokens":
                    error.failure_kind = "output_limit"
                    error.failure_code = "max_output_tokens"
                elif reason == "content_filter":
                    error.failure_code = "content_policy_violation"
                raise error
            parts = []
            for item in result["output"]:
                if item.get("type") != "message":
                    continue
                for part in item.get("content", []):
                    field = {"output_text": "text", "refusal": "refusal"}.get(part.get("type"))
                    if field and isinstance(part.get(field), str):
                        parts.append(part[field])
            answer = "\n".join(parts).strip()
            if not answer:
                raise ValueError("No answer")
        except (ValueError, TypeError, KeyError, AttributeError):
            error = RuntimeError("OpenAI returned no complete usable answer")
            error.failure_kind = "response"
            raise error from None
        self.last_model_used = result.get("model") if isinstance(result.get("model"), str) else model
        return answer
