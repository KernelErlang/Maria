"""Offerings: files the user hands Maria (text, code, PDFs, Word documents, images)."""

from __future__ import annotations

import io
import mimetypes
import re
import zipfile

MAX_ATTACHMENT = 20 * 1024 * 1024
MAX_TEXT = 400_000
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".xml", ".html", ".htm", ".css", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".pyi", ".rb", ".go", ".rs",
    ".java", ".kt", ".kts", ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".swift", ".m", ".php", ".pl", ".lua", ".r",
    ".sql", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".dockerfile", ".gradle", ".vue", ".svelte", ".tex", ".log",
    ".env.example", ".gitignore", ".srt", ".vtt", ".ipynb", ".scala", ".dart", ".ex", ".exs", ".erl", ".hs", ".ml",
    ".clj", ".lisp", ".el", ".vim", ".nix", ".tf", ".proto", ".graphql", ".org", ".adoc",
}


class AttachmentError(ValueError):
    pass


def guess_mime(name: str, declared: str | None = None) -> str:
    declared = (declared or "").split(";")[0].strip().lower()
    if declared and declared not in {"application/octet-stream", ""}:
        return declared
    guessed, _ = mimetypes.guess_type(name)
    if guessed:
        return guessed
    lowered = name.lower()
    if any(lowered.endswith(suffix) for suffix in TEXT_SUFFIXES):
        return "text/plain"
    return "application/octet-stream"


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > 50 * 1024 * 1024:
            raise AttachmentError("That document is too large to read.")
        xml = archive.read(info).decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"<w:br/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    for entity, char in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&")):
        text = text.replace(entity, char)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ("[PDF text extraction needs the optional 'pdf' extra: pip install \"maria-agent[pdf]\". "
                "Only the file name is visible to Maria.]")
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for number, page in enumerate(reader.pages[:300], 1):
        try:
            pages.append(f"[page {number}]\n{page.extract_text() or ''}")
        except Exception:   # a damaged page should not lose the rest
            pages.append(f"[page {number}: unreadable]")
    return "\n\n".join(pages)


def extract_text(name: str, mime: str, data: bytes) -> str:
    """Readable text for the model, or '' for images and unknown binaries."""
    lowered = name.lower()
    if mime in IMAGE_TYPES or mime.startswith("image/"):
        return ""
    try:
        if mime == "application/pdf" or lowered.endswith(".pdf"):
            return _pdf_text(data)[:MAX_TEXT]
        if lowered.endswith(".docx") or mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            return _docx_text(data)[:MAX_TEXT]
    except (zipfile.BadZipFile, KeyError, AttachmentError, ValueError) as exc:
        raise AttachmentError(f"Could not read {name}: {exc}") from exc
    if mime.startswith("text/") or mime in {"application/json", "application/xml", "application/javascript",
                                             "application/x-yaml", "application/toml", "application/sql"} \
            or any(lowered.endswith(suffix) for suffix in TEXT_SUFFIXES):
        return data[:MAX_TEXT * 2].decode("utf-8", "replace")[:MAX_TEXT]
    if b"\x00" not in data[:4096]:
        try:
            return data[:MAX_TEXT * 2].decode("utf-8")[:MAX_TEXT]
        except UnicodeDecodeError:
            pass
    raise AttachmentError(f"{name} is not a file Maria can read (try text, code, PDF, Word or an image).")


def prepare(name: str, declared_mime: str | None, data: bytes) -> tuple[str, str, str]:
    """Validate an upload. Returns (clean name, mime, extracted text)."""
    if not data:
        raise AttachmentError("The file is empty.")
    if len(data) > MAX_ATTACHMENT:
        raise AttachmentError("Files up to 20 MB, please.")
    clean = re.sub(r"[\x00-\x1f\x7f/\\]+", "_", (name or "file").strip())[:180] or "file"
    mime = guess_mime(clean, declared_mime)
    if mime.startswith("image/") and mime not in IMAGE_TYPES:
        raise AttachmentError("Images must be PNG, JPEG, GIF or WebP.")
    return clean, mime, extract_text(clean, mime, data)
