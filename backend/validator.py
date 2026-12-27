"""Validation module for DIVYAM (Section 4.4 & 4.6).

Validates every candidate MCQ using `is_valid(q)`, removes near-duplicate
questions, shuffles options while preserving the correct answer index, and
computes the acceptance rate (Equation 2, Section 5.3).
"""

from __future__ import annotations

import random
import re
from difflib import SequenceMatcher
from typing import Any


_NORMALIZE_RE = re.compile(r"[^a-z0-9\s]")
_SPACE_RE = re.compile(r"\s+")


def _normalize_text(text: str) -> str:
    return _SPACE_RE.sub(" ", _NORMALIZE_RE.sub(" ", str(text).lower())).strip()


def is_valid(q: dict[str, Any]) -> bool:
    """Exact core validation check from Section 4.6 of the project report.

    A question is accepted only if it has:
    - non-empty question statement
    - exactly 4 non-empty distinct options (case-insensitive trimmed check)
    - valid integer answer index in range(4) (rejects booleans!)
    - non-empty explanation
    """
    if not isinstance(q, dict):
        return False

    question = q.get("question")
    if not isinstance(question, str) or not question.strip():
        return False

    options = q.get("options", [])
    if not isinstance(options, list) or len(options) != 4:
        return False

    cleaned_opts = [str(opt).strip() for opt in options]
    if any(not opt for opt in cleaned_opts):
        return False
    if len({opt.lower() for opt in cleaned_opts}) != 4:
        return False

    answer = q.get("answer")
    if isinstance(answer, bool) or not isinstance(answer, int) or answer not in range(4):
        return False

    explanation = q.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        return False

    return True


def is_near_duplicate(q1_text: str, q2_text: str, threshold: float = 0.80) -> bool:
    """Detect exact or near-identical question statements."""
    n1 = _normalize_text(q1_text)
    n2 = _normalize_text(q2_text)
    if not n1 or not n2:
        return False
    if n1 == n2:
        return True
    if SequenceMatcher(None, n1, n2).ratio() >= threshold:
        return True

    # Also catch high token overlap for reordered wording
    t1 = set(n1.split())
    t2 = set(n2.split())
    if t1 and t2:
        jaccard = len(t1 & t2) / len(t1 | t2)
        if jaccard >= 0.78:
            return True
    return False


def shuffle_options(q: dict[str, Any], rng: random.Random | None = None) -> dict[str, Any]:
    """Shuffle the four options so the correct answer does not stay in one position."""
    generator = rng or random
    options = [str(opt).strip() for opt in q["options"]]
    correct_text = options[int(q["answer"])]

    indexed = list(enumerate(options))
    generator.shuffle(indexed)

    new_options = [text for _, text in indexed]
    new_answer = next(idx for idx, text in enumerate(new_options) if text == correct_text)

    return {
        "question": str(q["question"]).strip(),
        "options": new_options,
        "answer": new_answer,
        "explanation": str(q["explanation"]).strip(),
    }


def validate_and_filter(
    raw_questions: list[dict[str, Any]],
    *,
    max_questions: int | None = None,
    duplicate_threshold: float = 0.80,
    shuffle: bool = True,
    seed: int | None = None,
) -> dict[str, Any]:
    """Run format validation, deduplication, and option shuffling.

    Returns accepted questions plus Equation 2 metrics:
        acceptance_rate = (valid_count / generated_count) * 100
    """
    rng = random.Random(seed) if seed is not None else random.Random()
    generated_count = len(raw_questions)
    accepted: list[dict[str, Any]] = []
    rejected_invalid = 0
    rejected_duplicates = 0

    for item in raw_questions:
        if not is_valid(item):
            rejected_invalid += 1
            continue

        q_text = str(item["question"]).strip()
        if any(is_near_duplicate(q_text, existing["question"], duplicate_threshold) for existing in accepted):
            rejected_duplicates += 1
            continue

        cleaned = {
            "question": q_text,
            "options": [str(opt).strip() for opt in item["options"]],
            "answer": int(item["answer"]),
            "explanation": str(item["explanation"]).strip(),
        }
        accepted.append(shuffle_options(cleaned, rng) if shuffle else cleaned)

    valid_count = len(accepted)
    acceptance_rate = (valid_count / generated_count * 100.0) if generated_count > 0 else 0.0

    final_questions = accepted[:max_questions] if max_questions is not None else accepted

    return {
        "questions": final_questions,
        "generated_count": generated_count,
        "valid_count": valid_count,
        "rejected_invalid": rejected_invalid,
        "rejected_duplicates": rejected_duplicates,
        "acceptance_rate": round(acceptance_rate, 2),
    }
