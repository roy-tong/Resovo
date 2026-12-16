"""Zero-Dependency-Safe Text Extraction for Markdown, LaTeX, Text, and PDF Assets (RES-114).

Extraction order for ``.pdf`` files:
1. Optional ``pypdf`` / ``PyPDF2`` if installed in the environment.
2. System ``pdftotext`` binary if available on PATH.
3. Stdlib-only PDF stream extractor (supports uncompressed and FlateDecode text
   objects ``BT ... ET`` with literal ``(...)`` strings).

If a PDF is encrypted, image-only, or otherwise unreadable, returns
``("", "UNCHECKED_PDF_UNREADABLE")`` so callers report ``UNCHECKED`` rather
than silently claiming ``PASS``.
"""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import List, Tuple

TEXT_EXTENSIONS = (".md", ".tex", ".txt", ".bib", ".csv")
SUPPORTED_DOCUMENT_EXTENSIONS = TEXT_EXTENSIONS + (".pdf",)

_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_BT_ET_RE = re.compile(rb"BT(.*?)ET", re.S)
_PDF_STR_RE = re.compile(rb"\((?:\\.|[^\\()])*\)")


def _unescape_pdf_literal(raw: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            mapping = {
                ord("n"): ord("\n"),
                ord("r"): ord("\r"),
                ord("t"): ord("\t"),
                ord("b"): ord("\b"),
                ord("f"): ord("\f"),
                ord("("): ord("("),
                ord(")"): ord(")"),
                ord("\\"): ord("\\"),
            }
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
        out.append(ch)
        i += 1
    return out.decode("latin-1", errors="replace")


def _is_plausible_human_text(text: str) -> bool:
    """Reject binary font/image garbage accidentally matched inside PDF streams."""
    cleaned = text.strip()
    if len(cleaned) < 12:
        return False
    printable = sum(1 for ch in cleaned if ch.isprintable() or ch in "\n\r\t")
    if printable / len(cleaned) < 0.85:
        return False
    # Require a meaningful proportion of standard ASCII/Unicode word characters & spaces
    word_or_space = sum(
        1 for ch in cleaned if ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ("0" <= ch <= "9") or ch in " \n\r\t.,;:!?()[]-/'\"$%" or ("\u4e00" <= ch <= "\u9fff")
    )
    if word_or_space / len(cleaned) < 0.70:
        return False
    words = re.findall(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}", cleaned)
    return len(words) >= 3


def _extract_pdf_stdlib(raw_bytes: bytes) -> str:
    """Best-effort stdlib extractor for uncompressed and FlateDecode PDF text streams."""
    chunks: List[str] = []
    candidate_streams: List[bytes] = []

    for m in _STREAM_RE.finditer(raw_bytes):
        # Skip embedded raster images & font programs when detectable in preceding dict
        prefix = raw_bytes[max(0, m.start() - 200) : m.start()]
        if b"/Subtype /Image" in prefix or b"/Subtype/Image" in prefix or b"/Length1" in prefix:
            continue
        data = m.group(1)
        try:
            decompressed = zlib.decompress(data)
            candidate_streams.append(decompressed)
        except zlib.error:
            candidate_streams.append(data)

    # Also scan raw bytes in case a minimal PDF puts BT..ET directly
    if not candidate_streams:
        candidate_streams.append(raw_bytes)

    for stream in candidate_streams:
        for bt in _BT_ET_RE.finditer(stream):
            block = bt.group(1)
            parts: List[str] = []
            for sm in _PDF_STR_RE.finditer(block):
                lit = sm.group(0)[1:-1]
                text = _unescape_pdf_literal(lit)
                if text:
                    parts.append(text)
            if parts:
                chunks.append("\n".join(parts))

    combined = "\n".join(chunks).strip()
    return combined if _is_plausible_human_text(combined) else ""


def extract_pdf_text(path: Path) -> Tuple[str, str]:
    """Extract text from a PDF file. Returns ``(text, extractor_status)``."""
    if not path.is_file():
        return "", "MISSING_FILE"

    # 1. Optional pypdf / PyPDF2 / PyMuPDF (fitz) / pdfplumber
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            if getattr(reader, "is_encrypted", False):
                return "", "UNCHECKED_PDF_ENCRYPTED"
            pages = [(p.extract_text() or "") for p in reader.pages]
            text = "\n".join(pages).strip()
            if text:
                return text, f"{mod_name}_extractor"
        except Exception:
            pass

    try:
        fitz = __import__("fitz")
        doc = fitz.open(str(path))
        if getattr(doc, "needs_pass", False):
            return "", "UNCHECKED_PDF_ENCRYPTED"
        text = "\n".join(page.get_text() for page in doc).strip()
        doc.close()
        if text:
            return text, "pymupdf_extractor"
    except Exception:
        pass

    # 2. System pdftotext
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip(), "pdftotext_cli"
        except Exception:
            pass

    # 3. macOS built-in PDFKit via osascript JXA (zero third-party dependencies)
    if platform.system() == "Darwin":
        osascript = shutil.which("osascript")
        if osascript:
            jxa = (
                'ObjC.import("PDFKit");'
                'ObjC.import("Foundation");'
                "function run(argv){"
                "  var url = $.NSURL.fileURLWithPath(argv[0]);"
                "  var doc = $.PDFDocument.alloc.initWithURL(url);"
                '  if (!doc) return "__RESOVO_PDF_INVALID__";'
                '  if (doc.isLocked) return "__RESOVO_PDF_ENCRYPTED__";'
                "  var s = doc.string;"
                '  return s ? ObjC.unwrap(s) : "";'
                "}"
            )
            try:
                proc = subprocess.run(
                    [osascript, "-l", "JavaScript", "-e", jxa, str(path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if proc.returncode == 0:
                    out = proc.stdout.strip()
                    if out == "__RESOVO_PDF_ENCRYPTED__":
                        return "", "UNCHECKED_PDF_ENCRYPTED"
                    if out and out != "__RESOVO_PDF_INVALID__" and _is_plausible_human_text(out):
                        return out, "macos_pdfkit"
            except Exception:
                pass

    # 4. Stdlib stream fallback
    try:
        raw = path.read_bytes()
    except OSError:
        return "", "UNCHECKED_PDF_UNREADABLE"
    if not raw.startswith(b"%PDF"):
        return "", "UNCHECKED_PDF_INVALID_HEADER"
    if b"/Encrypt" in raw:
        return "", "UNCHECKED_PDF_ENCRYPTED"
    text = _extract_pdf_stdlib(raw)
    if text:
        return text, "stdlib_pdf_stream"
    return "", "UNCHECKED_PDF_UNREADABLE"


def extract_text_from_file(path: Path) -> Tuple[str, str]:
    """Extract text from supported text or PDF research artifacts."""
    if not path.is_file():
        return "", "MISSING_FILE"
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf_text(path)
    try:
        return path.read_text(encoding="utf-8", errors="replace"), "native_text"
    except OSError:
        return "", "UNCHECKED_READ_ERROR"
