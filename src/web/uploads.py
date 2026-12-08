"""Turn an uploaded screenplay (.txt or .pdf) into plain text for the report (Feature 8)."""
import io
import re
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
STEM_CHARS = 80


class UploadError(ValueError):
    """An upload the server refuses; the message is shown to the user."""


def safe_stem(filename: str) -> str:
    """The file name's stem with unusual characters replaced, safe to use as a file name."""
    stem = PurePath(filename.replace("\\", "/")).stem
    cleaned = re.sub(r"[^A-Za-z0-9 _.-]", "_", stem).strip(" .")[:STEM_CHARS].strip(" .")
    return cleaned or "script"


def _pdf_text(data: bytes) -> str:
    try:
        pages = PdfReader(io.BytesIO(data)).pages
        text = "\n".join(page.extract_text() or "" for page in pages)
    except (PyPdfError, ValueError, KeyError, TypeError) as error:  # pypdf raises these on broken files
        raise UploadError("The PDF could not be read.") from error
    if not text.strip():
        raise UploadError("The PDF has no extractable text; scanned PDFs are not supported.")
    return text


def upload_text(filename: str, data: bytes) -> str:
    """Script text from a .txt (UTF-8) or .pdf upload of at most 5 MB."""
    suffix = PurePath(filename).suffix.lower()
    if suffix not in {".txt", ".pdf"}:
        raise UploadError("Upload a .txt or .pdf screenplay.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("The file is larger than 5 MB.")
    if suffix == ".pdf":
        return _pdf_text(data)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise UploadError("The text file is not UTF-8.") from error
