import re
from collections import Counter

# Heuristic keyword rules, NOT a trained classifier.
_KEYWORDS = {
    "legal": ("agreement", "hereby", "liability", "clause", "jurisdiction", "pursuant"),
    "financial": ("revenue", "invoice", "balance", "fiscal", "profit", "expenses"),
    "technical": ("api", "function", "install", "configuration", "server", "error"),
    "academic": ("abstract", "methodology", "references", "hypothesis", "results"),
}


def classify(file_type: str, text: str) -> str:
    if file_type == "csv":
        return "tabular_data"
    if file_type == "json":
        return "structured_data"
    counts = Counter(re.findall(r"[a-z]+", text[:20000].lower()))
    scores = {label: sum(counts[k] for k in kws) for label, kws in _KEYWORDS.items()}
    label, score = max(scores.items(), key=lambda kv: kv[1])
    return label if score >= 3 else "general"


def build_metadata(filename: str, file_type: str, size_bytes: int, text: str,
                   extracted: dict[str, str]) -> dict[str, str]:
    meta = {
        "filename": filename,
        "file_type": file_type,
        "size_bytes": str(size_bytes),
        "char_count": str(len(text)),
        "word_count": str(len(text.split())),
        **extracted,
    }
    return {k: v[:500] for k, v in meta.items()}