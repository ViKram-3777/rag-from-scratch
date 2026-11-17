import io
import zipfile

ALLOWED_TYPES = {"pdf", "docx", "txt", "md", "csv", "json", "html"}
_TEXT_TYPES = {"txt", "md", "csv", "json", "html"}


def validate_upload(ext: str, data: bytes) -> None:
    """Raise ValueError with a user-safe message if the content doesn't match the extension."""
    if not data:
        raise ValueError("File is empty")
    if ext == "pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("File content is not a valid PDF")
    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise ValueError("File content is not a valid DOCX")
        except zipfile.BadZipFile:
            raise ValueError("File content is not a valid DOCX")
    if ext in _TEXT_TYPES and b"\x00" in data:
        raise ValueError("File appears to be binary, not text")