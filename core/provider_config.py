"""Determine which AI model providers have configured credentials.

Never log or return credential values through diagnostics.
"""


def available_providers(secrets, local_models=(), *, trained_lora_available=False):
    labels = ["LoRA (Yerel · Qwen3-8B deneysel)"] if trained_lora_available else []
    for name, label in (
        ("OPENAI_API_KEY", "OpenAI (ücretli API)"),
        ("GROQ_API_KEY", "Groq GPT-OSS (sağlayıcı kotası uygulanır)"),
        ("GOOGLE_API_KEY", "Google Gemini (hesap kotası uygulanır)"),
        ("OPENROUTER_API_KEY", "OpenRouter ücretsiz model havuzu (50 istek/gün sınırı)"),
    ):
        try:
            token = secrets[name]
        except (KeyError, FileNotFoundError):
            continue
        if isinstance(token, str) and token.strip():
            labels.append(label)
    labels.extend(f"Ollama (Yerel): {model}" for model in local_models if model)
    return tuple(labels)


def configured_credentials(secrets, environ):
    """Read credentials from Streamlit secrets or host environment."""
    credentials = {}
    for name in ("GROQ_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY"):
        try:
            value = secrets[name]
        except Exception:
            # Streamlit raises StreamlitSecretNotFoundError when no secrets
            # file/configuration exists; still allow host environment fallback.
            value = None
        if not isinstance(value, str) or not value.strip():
            value = environ.get(name)
        if isinstance(value, str) and value.strip():
            credentials[name] = value.strip()
    return credentials


def credential_presence(credentials):
    """Return only booleans for safe diagnostics; never return key contents."""
    return {
        name: bool(isinstance(credentials.get(name), str) and credentials[name].strip())
        for name in ("GROQ_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY")
    }

