import time

import httpx

from app.llm.base import LLMError, LLMResult


def _post(url: str, *, headers: dict, body: dict, timeout: float, provider: str) -> dict:
    try:
        resp = httpx.post(url, headers=headers, json=body, timeout=timeout)
    except httpx.HTTPError as exc:
        raise LLMError(f"{provider} request failed: {type(exc).__name__} (is it running at {url}?)") from exc
    if resp.status_code >= 400:
        raise LLMError(f"{provider} returned HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise LLMError(f"{provider} returned a non-JSON response") from exc


def _ms(t: float) -> float:
    return (time.perf_counter() - t) * 1000


class OllamaProvider:
    name = "ollama"

    def __init__(self, model: str, base_url: str, timeout: float) -> None:
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False) -> LLMResult:
        t = time.perf_counter()
        body = {"model": self.model, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "options": {"temperature": temperature, "num_predict": max_tokens}}
        if json_mode:
            body["format"] = "json"
        data = _post(f"{self.base_url}/api/chat", headers={}, body=body, timeout=self.timeout, provider="ollama")
        text = (data.get("message") or {}).get("content")
        if not isinstance(text, str):
            raise LLMError("ollama response had no message content")
        return LLMResult(text, self.name, self.model, int(data.get("prompt_eval_count") or 0),
                         int(data.get("eval_count") or 0), _ms(t))


class OpenAICompatibleProvider:
    """OpenAI, and any server that speaks its /chat/completions API (LM Studio, vLLM, ...)."""
    name = "openai"

    def __init__(self, model: str, base_url: str, api_key: str, timeout: float) -> None:
        self.model, self.base_url, self.api_key, self.timeout = model, base_url.rstrip("/"), api_key, timeout

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False) -> LLMResult:
        t = time.perf_counter()
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "temperature": temperature, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post(f"{self.base_url}/chat/completions", headers=headers, body=body,
                     timeout=self.timeout, provider="openai")
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("openai response had an unexpected shape") from exc
        if not isinstance(text, str):
            raise LLMError("openai response had no text content")
        usage = data.get("usage") or {}
        return LLMResult(text, self.name, self.model, int(usage.get("prompt_tokens") or 0),
                         int(usage.get("completion_tokens") or 0), _ms(t))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, base_url: str, api_key: str, timeout: float) -> None:
        self.model, self.base_url, self.api_key, self.timeout = model, base_url.rstrip("/"), api_key, timeout

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False) -> LLMResult:
        t = time.perf_counter()   # no JSON-mode flag in this API: the prompts demand JSON and the parser is defensive
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        body = {"model": self.model, "max_tokens": max_tokens, "temperature": temperature,
                "system": system, "messages": [{"role": "user", "content": prompt}]}
        data = _post(f"{self.base_url}/v1/messages", headers=headers, body=body,
                     timeout=self.timeout, provider="anthropic")
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise LLMError("anthropic response had an unexpected shape")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        usage = data.get("usage") or {}
        return LLMResult(text, self.name, self.model, int(usage.get("input_tokens") or 0),
                         int(usage.get("output_tokens") or 0), _ms(t))