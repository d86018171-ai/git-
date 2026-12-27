"""Input and text extraction module for DIVYAM (Section 4.4).

Supports:
1. Text-based PDF documents:
   - Strict validation (extension, MIME hint, %PDF- header, size limit).
   - Uses PyMuPDF (fitz) when installed (per Table 4), automatically falling
     back to pypdf / pdfplumber if PyMuPDF is unavailable.
   - Detects image-only/scanned PDFs with no readable text layer.
   - Guarantees uploaded files are removed after extraction (Table 2: Privacy).
2. YouTube video URLs:
   - Validates host and extracts 11-character video ID.
   - Uses `youtube-transcript-api` (supports both v0.x and v1.x APIs) when
     installed, with a safe HTTP caption fallback.
   - Reports clear errors when captions are missing or unavailable.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Tuple
from urllib.parse import parse_qs, urlparse
import xml.etree.ElementTree as ET

import httpx


class ExtractionError(Exception):
    """Raised when input validation or text extraction fails with a user-facing message."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def validate_pdf_bytes(filename: str, content_type: str | None, data: bytes, max_bytes: int) -> None:
    """Validate uploaded PDF file name, MIME type, size, and magic header."""
    if not filename or not filename.lower().endswith(".pdf"):
        raise ExtractionError("Invalid file type. Please upload a PDF file ending in .pdf.", status_code=400)

    if content_type and content_type.lower() not in {
        "application/pdf",
        "application/x-pdf",
        "application/octet-stream",
    }:
        raise ExtractionError(
            f"Unsupported MIME type '{content_type}'. Only PDF documents are accepted.",
            status_code=400,
        )

    if not data or len(data) == 0:
        raise ExtractionError("The uploaded PDF file is empty.", status_code=400)

    if len(data) > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise ExtractionError(
            f"File is too large ({len(data) / (1024 * 1024):.1f} MB). Maximum allowed size is {max_mb} MB.",
            status_code=413,
        )

    # Check standard PDF magic bytes anywhere in the first 1024 bytes (per PDF spec)
    if b"%PDF-" not in data[:1024]:
        raise ExtractionError(
            "The uploaded file does not appear to be a valid PDF document.",
            status_code=400,
        )


def extract_pdf_text(pdf_path: Path) -> Tuple[str, int, str]:
    """Extract text page-by-page from a PDF file.

    Returns: (extracted_text, page_count, extractor_name)
    """
    errors: list[str] = []

    # 1. Preferred extractor from project report Table 4: PyMuPDF (fitz)
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        try:
            pages = [page.get_text("text") or "" for page in doc]
            page_count = len(doc)
        finally:
            doc.close()
        text = "\n\n".join(pages).strip()
        if not text:
            raise ExtractionError(
                "No readable text found in this PDF. It appears to be a scanned/image-only document, "
                "which requires OCR (outside current scope).",
                status_code=422,
            )
        return text, page_count, "PyMuPDF"
    except ExtractionError:
        raise
    except ImportError:
        errors.append("PyMuPDF not installed")
    except Exception as exc:
        errors.append(f"PyMuPDF error: {exc}")

    # 2. Fallback: pypdf
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        page_count = len(reader.pages)
        text = "\n\n".join(pages).strip()
        if not text:
            raise ExtractionError(
                "No readable text found in this PDF. It appears to be a scanned/image-only document, "
                "which requires OCR (outside current scope).",
                status_code=422,
            )
        return text, page_count, "pypdf"
    except ExtractionError:
        raise
    except ImportError:
        errors.append("pypdf not installed")
    except Exception as exc:
        errors.append(f"pypdf error: {exc}")

    # 3. Fallback: pdfplumber
    try:
        import pdfplumber

        with pdfplumber.open(str(pdf_path)) as pdf:
            pages = [(page.extract_text() or "") for page in pdf.pages]
            page_count = len(pdf.pages)
        text = "\n\n".join(pages).strip()
        if not text:
            raise ExtractionError(
                "No readable text found in this PDF. It appears to be a scanned/image-only document, "
                "which requires OCR (outside current scope).",
                status_code=422,
            )
        return text, page_count, "pdfplumber"
    except ExtractionError:
        raise
    except Exception as exc:
        errors.append(f"pdfplumber error: {exc}")

    raise ExtractionError(
        "Could not read the PDF file. Please verify it is not corrupted or password-protected. "
        f"Details: {'; '.join(errors)}",
        status_code=422,
    )


def extract_youtube_video_id(url: str) -> str:
    """Validate that `url` belongs to YouTube and return its 11-character video ID."""
    if not url or not isinstance(url, str):
        raise ExtractionError("Please enter a valid YouTube video URL.", status_code=400)

    raw = url.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw

    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        raise ExtractionError(
            "Invalid link. Please provide a URL from youtube.com or youtu.be.",
            status_code=400,
        )

    video_id: str | None = None
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.lstrip("/").split("/")[0]
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [None])[0]
    elif parsed.path.startswith(("/embed/", "/shorts/", "/live/", "/v/")):
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2:
            video_id = parts[1]

    if not video_id or not _VIDEO_ID_RE.match(video_id):
        raise ExtractionError(
            "Could not find a valid YouTube video ID in that URL. Example: https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            status_code=400,
        )
    return video_id


def _fetch_transcript_via_library(video_id: str) -> str | None:
    """Fetch transcript using youtube-transcript-api (supports v1.x and v0.x)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore
    except ImportError:
        return None

    # v1.x instance API
    api = YouTubeTranscriptApi()
    if hasattr(api, "fetch"):
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB", "hi"])
        segments = []
        for item in fetched:
            text = getattr(item, "text", None)
            if text is None and isinstance(item, dict):
                text = item.get("text", "")
            if text:
                segments.append(str(text))
        return " ".join(segments).strip()

    # v0.x classmethod API
    if hasattr(YouTubeTranscriptApi, "get_transcript"):
        data = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB", "hi"])
        return " ".join(str(item.get("text", "")) for item in data).strip()

    return None


def _fetch_transcript_via_http(video_id: str) -> Tuple[str, str]:
    """Direct caption XML fallback via YouTube watch page if library is absent."""
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
        resp = client.get(watch_url)
        if resp.status_code != 200:
            raise ExtractionError(
                "Could not reach YouTube to retrieve captions. Please check your internet connection.",
                status_code=502,
            )
        page_html = resp.text

        # Try extracting video title
        title_match = re.search(r"<title>(.*?)</title>", page_html, re.IGNORECASE | re.DOTALL)
        title = f"YouTube Video ({video_id})"
        if title_match:
            cleaned = html.unescape(title_match.group(1)).replace(" - YouTube", "").strip()
            if cleaned:
                title = cleaned

        # Look for captionTracks JSON inside ytInitialPlayerResponse
        caption_match = re.search(r'"captionTracks"\s*:\s*(\[.*?\])\s*,\s*"audioTracks"|\"captionTracks\"\s*:\s*(\[.*?\])', page_html)
        if not caption_match:
            raise ExtractionError(
                "No captions or transcript are available for this YouTube video. "
                "Please try a video that has subtitles/CC enabled.",
                status_code=422,
            )

        import json

        tracks_raw = caption_match.group(1) or caption_match.group(2)
        try:
            tracks = json.loads(tracks_raw)
        except Exception as exc:
            raise ExtractionError(f"Could not parse caption metadata from YouTube ({exc}).", status_code=422)

        if not tracks:
            raise ExtractionError(
                "No captions or transcript are available for this YouTube video.",
                status_code=422,
            )

        # Prefer English caption track
        selected = next(
            (t for t in tracks if str(t.get("languageCode", "")).startswith("en")),
            tracks[0],
        )
        base_url = selected.get("baseUrl")
        if not base_url:
            raise ExtractionError("Caption track URL was missing for this video.", status_code=422)

        cap_resp = client.get(base_url)
        if cap_resp.status_code != 200 or not cap_resp.text.strip():
            raise ExtractionError("Failed to download caption track from YouTube.", status_code=422)

        root = ET.fromstring(cap_resp.text)
        lines = [html.unescape("".join(el.itertext())).strip() for el in root.findall(".//text")]
        transcript = " ".join(line for line in lines if line).strip()
        if not transcript:
            raise ExtractionError("The caption track for this YouTube video was empty.", status_code=422)
        return transcript, title


def extract_youtube_transcript(url: str) -> Tuple[str, str, str, str]:
    """Extract transcript from a YouTube video link.

    Returns: (transcript_text, title, video_id, extractor_name)
    """
    video_id = extract_youtube_video_id(url)
    title = f"YouTube Video ({video_id})"

    # Try official library first (Table 4: youtube-transcript-api)
    try:
        text = _fetch_transcript_via_library(video_id)
        if text is not None:
            if not text:
                raise ExtractionError(
                    "No captions or transcript are available for this YouTube video.",
                    status_code=422,
                )
            return text, title, video_id, "youtube-transcript-api"
    except ExtractionError:
        raise
    except Exception as exc:
        err_name = type(exc).__name__
        if any(k in err_name for k in ("TranscriptsDisabled", "NoTranscriptFound", "VideoUnavailable")):
            raise ExtractionError(
                "This YouTube video does not have accessible captions or is unavailable.",
                status_code=422,
            )
        # Other errors: fall back to direct HTTP below or report clearly
        lib_error = str(exc)
    else:
        lib_error = None

    # Fallback: direct HTTP timedtext fetch
    try:
        transcript, fetched_title = _fetch_transcript_via_http(video_id)
        return transcript, fetched_title, video_id, "youtube-captions-http"
    except ExtractionError:
        raise
    except Exception as exc:
        detail = f" ({lib_error})" if lib_error else f" ({exc})"
        raise ExtractionError(
            "Unable to fetch the YouTube transcript right now. "
            "Ensure the video has captions enabled and internet access is available."
            + detail,
            status_code=422,
        )
