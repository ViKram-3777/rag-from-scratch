import re
import unicodedata

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(text: str, dehyphenate: bool = False) -> str:
    text = unicodedata.normalize("NFKC", text)  # folds ligatures, NBSP, full-width chars
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    if dehyphenate:  # PDF line-wrap artefacts: "retriev-\nal" -> "retrieval"
        text = re.sub(r"([a-z])-\n([a-z])", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()