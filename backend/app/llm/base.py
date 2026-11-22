from dataclasses import dataclass
from typing import Protocol


class LLMError(Exception):
    """Any provider failure: network, HTTP status, bad response shape or bad configuration."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, system: str, prompt: str, *, temperature: float = 0.0,
                 max_tokens: int = 512, json_mode: bool = False) -> LLMResult: ...