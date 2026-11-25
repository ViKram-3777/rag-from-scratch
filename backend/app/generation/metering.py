import re

from app.generation.tokens import estimate_tokens
from app.llm.base import LLMResult


class MeteredLLM:
    """Wraps a provider and records every call (task, tokens, latency) for the trace and cost estimate."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.calls: list[dict] = []

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def model(self) -> str:
        return self.inner.model

    def complete(self, system, prompt, **kw) -> LLMResult:
        res = self.inner.complete(system, prompt, **kw)
        m = re.match(r"TASK: (\w+)", system)
        estimated = res.prompt_tokens == 0 and res.completion_tokens == 0   # provider reported no usage
        self.calls.append({
            "task": m.group(1) if m else "unknown",
            "prompt_tokens": estimate_tokens(system + prompt) if estimated else res.prompt_tokens,
            "completion_tokens": estimate_tokens(res.text) if estimated else res.completion_tokens,
            "ms": round(res.latency_ms, 1), "tokens_estimated": estimated})
        return res

    def usage(self, in_price: float, out_price: float) -> dict:
        pt = sum(c["prompt_tokens"] for c in self.calls)
        ct = sum(c["completion_tokens"] for c in self.calls)
        return {"provider": self.inner.name, "model": self.inner.model, "llm_calls": len(self.calls),
                "prompt_tokens": pt, "completion_tokens": ct,
                "estimated_cost_usd": round(pt * in_price / 1e6 + ct * out_price / 1e6, 6),
                "token_counts_estimated": any(c["tokens_estimated"] for c in self.calls),
                "calls": self.calls}