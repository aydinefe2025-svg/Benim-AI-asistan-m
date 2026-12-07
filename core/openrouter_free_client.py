"""OpenRouter adapter pinned to its free-model router; never selects paid IDs."""
from __future__ import annotations

import json
import http.client
import urllib.error
import urllib.request

from core.safety_policy import safe_response_for_prompt


MAX_RESPONSE_BYTES = 1_048_576


class _RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward credentials or prompt data to any redirect target.
        return None


def _open(request, *, timeout):
    # Per-request opener; no process-global urllib configuration changes.
    return urllib.request.build_opener(_RejectRedirect()).open(request, timeout=timeout)


class OpenRouterError(RuntimeError):
    """A sanitized OpenRouter failure without credentials or response bodies."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 failure_kind: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.failure_kind = failure_kind


class OpenRouterFreeClient:
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key: str, *, timeout: float = 25.0,
                 max_output_tokens: int = 1000) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("OpenRouter API key is required")
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("Timeout must be positive")
        if type(max_output_tokens) is not int or max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be a positive integer")
        self._api_key = api_key.strip()
        self.timeout = float(timeout)
        self.max_output_tokens = max_output_tokens
        self.last_model_used: str | None = None

    def chat(self, model: str, system: str, prompt: str, *, temperature: float = 0.2) -> str:
        safe_response = safe_response_for_prompt(prompt)
        if safe_response is not None:
            return safe_response
        # Ignore caller-supplied model names, including paid model IDs. This adapter
        # always uses OpenRouter's explicitly free model pool.
        if not isinstance(system, str) or not isinstance(prompt, str):
            raise ValueError("System and prompt must be strings")
        payload = json.dumps({
            "model": "openrouter/free",
            # Do not route prompts to providers that retain or train on them.
            # If no eligible free endpoint exists, fail closed instead.
            "provider": {"data_collection": "deny", "zdr": True},
            "messages": [
                {"role": "system", "content": system[:12000]},
                {"role": "user", "content": prompt[:30000]},
            ],
            "temperature": temperature,
            "max_tokens": self.max_output_tokens,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://cano.local",
                "X-Title": "CANO free provider pool",
            },
            method="POST",
        )
        try:
            with _open(request, timeout=self.timeout) as response:
                declared = getattr(response, "headers", {}).get("Content-Length")
                if declared is not None:
                    try:
                        size = int(declared)
                    except (TypeError, ValueError):
                        raise OpenRouterError("OpenRouter returned an invalid response length", failure_kind="response") from None
                    if not 0 <= size <= MAX_RESPONSE_BYTES:
                        raise OpenRouterError("OpenRouter response exceeds size limit", failure_kind="response")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if declared is not None and len(raw) != size:
                    raise OpenRouterError("OpenRouter response interrupted", failure_kind="network")
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise OpenRouterError("OpenRouter response exceeds size limit", failure_kind="response")
                result = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise OpenRouterError(f"OpenRouter request failed (HTTP {exc.code})",
                                  status_code=exc.code) from None
        except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError) as exc:
            raise OpenRouterError(
                f"OpenRouter request failed ({type(exc).__name__})",
                failure_kind=("network" if isinstance(exc, (OSError, http.client.HTTPException))
                              else "response" if isinstance(exc, (json.JSONDecodeError, UnicodeError))
                              else "unknown"),
            ) from None
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            model_used = result.get("model")
        except (KeyError, IndexError, TypeError):
            raise OpenRouterError("OpenRouter returned an invalid response", failure_kind="response") from None
        if not isinstance(content, str) or not content.strip():
            raise OpenRouterError("OpenRouter returned no usable text", failure_kind="response")
        self.last_model_used = model_used if isinstance(model_used, str) else "openrouter/free"
        return content.strip()

