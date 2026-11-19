import re

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)   # letters/digits in any script; '_' excluded
MAX_TERM_LEN = 64
STOPWORDS = frozenset(
    "a an and are as at be but by for from has have he her his i if in into is it its of on or our "
    "she so than that the their them then there these they this to was we were what when which who "
    "will with you your".split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase, split on non-alphanumerics, drop stopwords. No stemming (known limitation)."""
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) <= MAX_TERM_LEN]