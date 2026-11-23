from fastapi import HTTPException

from app.core.config import Settings, get_settings
from app.llm.base import LLMError, LLMProvider
from app.llm.mock import MockLLM
from app.llm.providers import AnthropicProvider, OllamaProvider, OpenAICompatibleProvider

_DEFAULT_URLS = {"ollama": "http://host.docker.internal:11434", "openai": "https://api.openai.com/v1",
                 "anthropic": "https://api.anthropic.com"}


def build_llm(s: Settings) -> LLMProvider:
    p = s.llm_provider.strip().lower()
    if p == "mock":
        return MockLLM()
    if p not in _DEFAULT_URLS:
        raise LLMError(f"Unknown LLM_PROVIDER '{s.llm_provider}'. Use ollama, openai, anthropic or mock.")
    if not s.llm_model:
        raise LLMError("LLM_MODEL is not set")
    base = s.llm_base_url or _DEFAULT_URLS[p]
    if p == "ollama":
        return OllamaProvider(s.llm_model, base, s.llm_timeout_s)
    if p == "openai":   # the key is optional: local OpenAI-compatible servers often need none
        return OpenAICompatibleProvider(s.llm_model, base, s.llm_api_key, s.llm_timeout_s)
    if not s.llm_api_key:
        raise LLMError("LLM_API_KEY is not set (required for anthropic)")
    return AnthropicProvider(s.llm_model, base, s.llm_api_key, s.llm_timeout_s)


def get_llm() -> LLMProvider:
    """FastAPI dependency. Tests replace it with app.dependency_overrides."""
    try:
        return build_llm(get_settings())
    except LLMError as exc:
        raise HTTPException(503, f"LLM provider not available: {exc}")