"""Minimal Ollama HTTP client using only the Python standard library."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from core.safety_policy import safe_response_for_prompt


class OllamaError(RuntimeError):
    """Raised when Ollama is unreachable or returns an invalid response."""


class _NoBenchmarkRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "Benchmark redirect rejected", headers, fp)


class OllamaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: int = 180,
                 max_output_tokens: int | None = None,
                 think: bool | None = None, *,
                 repeatable_benchmark: bool = False) -> None:
        # Opt-in cold-load profile for bounded local measurements only.
        # This is not a guarantee of determinism on other models/backends.
        if type(repeatable_benchmark) is not bool:
            raise ValueError("repeatable_benchmark must be a boolean")
        if repeatable_benchmark and (
            think is True or max_output_tokens not in (None, 160)
        ):
            raise ValueError("Benchmark mode uses fixed inference options")
        if max_output_tokens is not None and (
            type(max_output_tokens) is not int or max_output_tokens <= 0
        ):
            raise ValueError("max_output_tokens must be a positive integer")
        if think is not None and type(think) is not bool:
            raise ValueError("think must be a boolean or None")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self.think = think
        self.repeatable_benchmark = repeatable_benchmark

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"} if data is not None else {},
            method="POST" if data is not None else "GET",
        )
        try:
            # Keep local benchmark requests on the explicit endpoint, regardless
            # of environment proxy settings or server redirect responses.
            opener = (urllib.request.build_opener(
                urllib.request.ProxyHandler({}), _NoBenchmarkRedirect()).open
                if self.repeatable_benchmark else urllib.request.urlopen)
            with opener(request, timeout=self.timeout) as response:
                decoded = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise OllamaError(f"Ollama HTTP {exc.code} at {path}: {body}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise OllamaError(f"Ollama request failed at {path}: {exc}") from exc
        if not isinstance(decoded, dict):
            raise OllamaError(f"Ollama returned an unexpected response for {path}")
        return decoded

    def list_models(self) -> list[str]:
        response = self._request("/api/tags")
        models = response.get("models", [])
        return [str(model.get("name", "")) for model in models if model.get("name")]

    def chat(self, model: str, system: str, prompt: str, *, temperature: float = 0.2) -> str:
        return self.chat_messages(
            model,
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=temperature,
        )

    def chat_messages(self, model: str, messages: list[dict[str, str]], *, temperature: float = 0.2) -> str:
        if not model.strip():
            raise ValueError("Model name cannot be empty")
        if not messages or any(
            message.get("role") not in {"system", "user", "assistant"}
            or not isinstance(message.get("content"), str)
            for message in messages
        ):
            raise ValueError("Messages must contain valid chat roles and string content")
        user_messages = [message["content"] for message in messages if message["role"] == "user"]
        if user_messages:
            safe_response = safe_response_for_prompt(user_messages[-1])
            if safe_response is not None:
                return safe_response
        response = self._request(
            "/api/chat",
            {
                "model": model,
                "stream": False,
                "messages": messages,
                **({"keep_alive": 0, "think": False} if self.repeatable_benchmark
                   else {"think": self.think} if self.think is not None else {}),
                "options": ({"temperature": 0, "seed": 137, "num_ctx": 4096,
                             "num_predict": 160} if self.repeatable_benchmark else {
                    "temperature": temperature,
                    **({"num_predict": self.max_output_tokens}
                       if self.max_output_tokens is not None else {}),
                }),
            },
        )
        message = response.get("message", {})
        content = message.get("content", "") if isinstance(message, dict) else ""
        if not isinstance(content, str) or not content.strip():
            raise OllamaError("Ollama returned an empty message")
        return content.strip()


def local_benchmark_route(selected, available_models, base_url="http://127.0.0.1:11434"):
    """Offer the cold-load profile only for a selected, installed loopback model."""
    from urllib.parse import urlsplit
    prefix = "Ollama (Yerel): "
    if not isinstance(selected, str) or not selected.startswith(prefix):
        return None
    model = selected[len(prefix):]
    if not model or model not in available_models:
        return None
    try:
        parsed = urlsplit(base_url)
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            return None
        parsed.port  # Reject invalid ports before constructing the client.
    except (TypeError, ValueError, AttributeError):
        return None
    return OllamaClient(base_url, repeatable_benchmark=True), model
