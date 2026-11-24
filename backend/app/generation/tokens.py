import math


def estimate_tokens(text: str) -> int:
    """Cheap token ESTIMATE (no tokenizer download): the larger of chars/4 and words*1.3.
    Used for budgeting only; reported usage comes from the provider when it gives numbers."""
    if not text:
        return 0
    return max(1, math.ceil(max(len(text) / 4, len(text.split()) * 1.3)))