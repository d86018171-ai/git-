"""Preprocessing module for DIVYAM (Section 4.4 & 4.6).

Cleans extracted PDF text or YouTube captions by removing repeated headers,
isolated page numbers, sound descriptions like [Music], and extra whitespace.
Splits text into overlapping chunks using `make_chunks(text, size=800, overlap=80)`.
"""

from __future__ import annotations

import math
import re
from collections import Counter


# Caption cues commonly found in YouTube transcripts
_CAPTION_MARKER_RE = re.compile(
    r"\[(?:music|applause|laughter|cheering|silence|inaudible|sound|bell|intro|outro|crosstalk)[^\]]*\]"
    r"|\((?:music|applause|laughter|cheering|silence|inaudible|sound|sighs?)[^\)]*\)"
    r"|♪+",
    re.IGNORECASE,
)
_PAGE_LINE_RE = re.compile(r"^\s*(?:page\s+\d+(?:\s+of\s+\d+)?|\d{1,4}|[-–—]\s*\d+\s*[-–—])\s*$", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_DEHYPHEN_RE = re.compile(r"([A-Za-z])-\s*\n\s*([A-Za-z])")


def clean_text(raw_text: str) -> str:
    """Clean raw extracted PDF text or transcript captions."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    # Fix line-break hyphenated words (common in PDFs)
    text = _DEHYPHEN_RE.sub(r"\1\2", text)
    # Strip caption markers like [Music] or (laughter)
    text = _CAPTION_MARKER_RE.sub(" ", text)

    lines = [line.strip() for line in text.split("\n")]

    # Detect repeated headers/footers (lines appearing >= 3 times and relatively short)
    counts = Counter(
        line.lower()
        for line in lines
        if 3 <= len(line) <= 90 and not _PAGE_LINE_RE.match(line)
    )
    repeated = {line for line, freq in counts.items() if freq >= 3}

    cleaned_lines: list[str] = []
    for line in lines:
        if not line:
            cleaned_lines.append("")
            continue
        if _PAGE_LINE_RE.match(line):
            continue
        if line.lower() in repeated:
            continue
        line = _WHITESPACE_RE.sub(" ", line)
        cleaned_lines.append(line)

    joined = "\n".join(cleaned_lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined).strip()
    return joined


def make_chunks(text: str, size: int = 800, overlap: int = 80) -> list[str]:
    """Split text into overlapping word chunks (exact implementation from report Section 4.6)."""
    words = text.split()
    if not words:
        return []
    if size <= 0:
        raise ValueError("Chunk size must be positive.")
    if overlap >= size:
        overlap = max(0, size // 10)
    step = size - overlap
    return [" ".join(words[i : i + size]) for i in range(0, len(words), step)]


def estimate_chunk_count(word_count: int, size: int = 800, overlap: int = 80) -> int:
    """Equation 3 from report Section 5.3: ceil(W / (S - O))."""
    if word_count <= 0:
        return 0
    return math.ceil(word_count / (size - overlap))


def allocate_questions_across_chunks(total_questions: int, num_chunks: int) -> list[int]:
    """Spread requested questions evenly across all chunks."""
    if num_chunks <= 0 or total_questions <= 0:
        return []
    base = total_questions // num_chunks
    remainder = total_questions % num_chunks
    return [base + (1 if idx < remainder else 0) for idx in range(num_chunks)]
