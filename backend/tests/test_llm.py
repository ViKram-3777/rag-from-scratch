import httpx
import pytest

from app.core.config import get_settings
from app.llm.base import LLMError
from app.llm.mock import MockLLM
from app.llm.providers import AnthropicProvider, OllamaProvider, OpenAICompatibleProvider
from app.llm.registry import build_llm


def _fake_post(captured, payload, status=200):
    def _post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers or {}, json=json, timeout=timeout)
        return httpx.Response(status, json=payload, request=httpx.Request("POST", url))
    return _post


def test_ollama_request_and_parse(monkeypatch):
    cap = {}
    monkeypatch.setattr(httpx, "post", _fake_post(cap, {"message": {"content": '{"a":1}'},
                                                        "prompt_eval_count": 12, "eval_count": 7}))
    res = OllamaProvider("llama3.2:3b", "http://host:11434/", 5).complete(
        "sys", "hi", temperature=0.1, max_tokens=50, json_mode=True)
    assert cap["url"] == "http://host:11434/api/chat"
    assert cap["json"]["format"] == "json" and cap["json"]["stream"] is False
    assert cap["json"]["options"] == {"temperature": 0.1, "num_predict": 50}
    assert cap["json"]["messages"][0] == {"role": "system", "content": "sys"}
    assert (res.text, res.prompt_tokens, res.completion_tokens, res.provider) == ('{"a":1}', 12, 7, "ollama")


def test_openai_compatible_request_and_parse(monkeypatch):
    cap = {}
    payload = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}}
    monkeypatch.setattr(httpx, "post", _fake_post(cap, payload))
    res = OpenAICompatibleProvider("gpt-x", "https://api.example.com/v1", "sk-test", 5).complete(
        "s", "p", json_mode=True)
    assert cap["url"] == "https://api.example.com/v1/chat/completions"
    assert cap["headers"]["Authorization"] == "Bearer sk-test"
    assert cap["json"]["response_format"] == {"type": "json_object"}
    assert (res.text, res.prompt_tokens, res.completion_tokens) == ("ok", 3, 1)
    OpenAICompatibleProvider("m", "http://local/v1", "", 5).complete("s", "p")
    assert "Authorization" not in cap["headers"]


def test_anthropic_request_and_parse(monkeypatch):
    cap = {}
    payload = {"content": [{"type": "text", "text": "hello"}], "usage": {"input_tokens": 4, "output_tokens": 2}}
    monkeypatch.setattr(httpx, "post", _fake_post(cap, payload))
    res = AnthropicProvider("claude-x", "https://api.anthropic.com", "key", 5).complete("sys", "user")
    assert cap["url"] == "https://api.anthropic.com/v1/messages"
    assert cap["headers"]["x-api-key"] == "key" and "anthropic-version" in cap["headers"]
    assert cap["json"]["system"] == "sys" and cap["json"]["messages"] == [{"role": "user", "content": "user"}]
    assert (res.text, res.prompt_tokens, res.completion_tokens) == ("hello", 4, 2)


def test_http_error_becomes_llm_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", _fake_post({}, {"error": "boom"}, status=500))
    with pytest.raises(LLMError, match="HTTP 500"):
        OllamaProvider("m", "http://x", 5).complete("s", "p")


def test_connection_error_becomes_llm_error(monkeypatch):
    def boom(*a, **kw):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(LLMError, match="request failed"):
        OllamaProvider("m", "http://x", 5).complete("s", "p")


def test_registry_builds_providers_and_rejects_bad_config():
    s = get_settings()
    assert isinstance(build_llm(s.model_copy(update={"llm_provider": "mock"})), MockLLM)
    o = build_llm(s.model_copy(update={"llm_provider": "ollama", "llm_model": "m", "llm_base_url": ""}))
    assert isinstance(o, OllamaProvider) and o.base_url == "http://host.docker.internal:11434"
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        build_llm(s.model_copy(update={"llm_provider": "anthropic", "llm_model": "m", "llm_api_key": ""}))
    with pytest.raises(LLMError, match="Unknown"):
        build_llm(s.model_copy(update={"llm_provider": "nope"}))
    with pytest.raises(LLMError, match="LLM_MODEL"):
        build_llm(s.model_copy(update={"llm_provider": "ollama", "llm_model": ""}))


def test_mock_llm_is_deterministic():
    import json
    m = MockLLM()
    a = m.complete("TASK: expand\nN: 2\nx", "<query>cats</query>")
    b = m.complete("TASK: expand\nN: 2\nx", "<query>cats</query>")
    assert a.text == b.text and len(json.loads(a.text)["queries"]) == 2 and a.provider == "mock"