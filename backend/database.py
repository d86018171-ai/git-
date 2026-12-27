"""SQLite database layer for DIVYAM.

Schema follows Table 6 of the mini project report:
- sources:   id, type, title, created_at
- quizzes:   id, source_id, difficulty (+ metadata columns for analytics)
- questions: id, quiz_id, text, options (JSON), answer (0..3), explanation
- attempts:  id, quiz_id, score, taken_at (+ detail columns for review/history)
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def init_db(db_path: Path | None = None) -> None:
    """Create tables if they do not already exist."""
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL CHECK(type IN ('pdf', 'youtube')),
                title TEXT NOT NULL,
                word_count INTEGER DEFAULT 0,
                chunk_count INTEGER DEFAULT 0,
                source_ref TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NOT NULL,
                difficulty TEXT NOT NULL CHECK(difficulty IN ('easy', 'medium', 'hard')),
                question_count INTEGER NOT NULL DEFAULT 0,
                engine_used TEXT NOT NULL DEFAULT 'local-nlp',
                generated_raw INTEGER NOT NULL DEFAULT 0,
                valid_count INTEGER NOT NULL DEFAULT 0,
                acceptance_rate REAL NOT NULL DEFAULT 0.0,
                generation_time_sec REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                options TEXT NOT NULL,
                answer INTEGER NOT NULL CHECK(answer BETWEEN 0 AND 3),
                explanation TEXT NOT NULL,
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                score REAL NOT NULL,
                correct_count INTEGER NOT NULL DEFAULT 0,
                total_questions INTEGER NOT NULL DEFAULT 0,
                answers_json TEXT NOT NULL DEFAULT '{}',
                taken_at TEXT NOT NULL,
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def save_quiz_bundle(
    *,
    source_type: str,
    title: str,
    source_ref: str,
    word_count: int,
    chunk_count: int,
    difficulty: str,
    questions: list[dict[str, Any]],
    engine_used: str,
    generated_raw: int,
    valid_count: int,
    acceptance_rate: float,
    generation_time_sec: float,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist source, quiz, and validated questions inside a single transaction."""
    now = _utc_now_iso()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO sources (type, title, word_count, chunk_count, source_ref, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (source_type, title, word_count, chunk_count, source_ref, now),
        )
        source_id = cur.lastrowid

        cur = conn.execute(
            """
            INSERT INTO quizzes (
                source_id, difficulty, question_count, engine_used,
                generated_raw, valid_count, acceptance_rate, generation_time_sec, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id,
                difficulty,
                len(questions),
                engine_used,
                generated_raw,
                valid_count,
                round(acceptance_rate, 2),
                round(generation_time_sec, 3),
                now,
            ),
        )
        quiz_id = cur.lastrowid

        for q in questions:
            conn.execute(
                """
                INSERT INTO questions (quiz_id, text, options, answer, explanation)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    q["question"],
                    json.dumps(q["options"], ensure_ascii=False),
                    int(q["answer"]),
                    q["explanation"],
                ),
            )

    return {
        "quiz_id": quiz_id,
        "source_id": source_id,
        "title": title,
        "source_type": source_type,
        "difficulty": difficulty,
        "question_count": len(questions),
        "word_count": word_count,
        "chunk_count": chunk_count,
        "engine_used": engine_used,
        "generated_raw": generated_raw,
        "valid_count": valid_count,
        "acceptance_rate": round(acceptance_rate, 2),
        "generation_time_sec": round(generation_time_sec, 3),
        "created_at": now,
    }


def get_quiz_without_answers(quiz_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch quiz metadata and questions WITHOUT revealing answers or explanations."""
    with get_conn(db_path) as conn:
        quiz_row = conn.execute(
            """
            SELECT q.id, q.difficulty, q.question_count, q.engine_used,
                   q.generated_raw, q.valid_count, q.acceptance_rate,
                   q.generation_time_sec, q.created_at,
                   s.type AS source_type, s.title AS title,
                   s.word_count AS word_count, s.chunk_count AS chunk_count,
                   s.source_ref AS source_ref
            FROM quizzes q
            JOIN sources s ON q.source_id = s.id
            WHERE q.id = ?
            """,
            (quiz_id,),
        ).fetchone()
        if not quiz_row:
            return None

        question_rows = conn.execute(
            """
            SELECT id, text, options
            FROM questions
            WHERE quiz_id = ?
            ORDER BY id ASC
            """,
            (quiz_id,),
        ).fetchall()

    questions = [
        {
            "id": row["id"],
            "question": row["text"],
            "options": json.loads(row["options"]),
        }
        for row in question_rows
    ]
    result = dict(quiz_row)
    result["questions"] = questions
    return result


def get_quiz_with_answers(quiz_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Internal server helper to grade quiz submissions."""
    with get_conn(db_path) as conn:
        quiz_row = conn.execute(
            """
            SELECT q.id, q.difficulty, q.question_count, q.engine_used,
                   q.generated_raw, q.valid_count, q.acceptance_rate,
                   q.generation_time_sec, q.created_at,
                   s.type AS source_type, s.title AS title,
                   s.word_count AS word_count, s.chunk_count AS chunk_count
            FROM quizzes q
            JOIN sources s ON q.source_id = s.id
            WHERE q.id = ?
            """,
            (quiz_id,),
        ).fetchone()
        if not quiz_row:
            return None

        question_rows = conn.execute(
            """
            SELECT id, text, options, answer, explanation
            FROM questions
            WHERE quiz_id = ?
            ORDER BY id ASC
            """,
            (quiz_id,),
        ).fetchall()

    result = dict(quiz_row)
    result["questions"] = [
        {
            "id": row["id"],
            "question": row["text"],
            "options": json.loads(row["options"]),
            "answer": int(row["answer"]),
            "explanation": row["explanation"],
        }
        for row in question_rows
    ]
    return result


def record_attempt(
    *,
    quiz_id: int,
    score: float,
    correct_count: int,
    total_questions: int,
    answers_map: dict[str, int | None],
    db_path: Path | None = None,
) -> dict[str, Any]:
    now = _utc_now_iso()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO attempts (quiz_id, score, correct_count, total_questions, answers_json, taken_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                round(score, 2),
                correct_count,
                total_questions,
                json.dumps(answers_map),
                now,
            ),
        )
        attempt_id = cur.lastrowid
    return {
        "attempt_id": attempt_id,
        "quiz_id": quiz_id,
        "score": round(score, 2),
        "correct_count": correct_count,
        "total_questions": total_questions,
        "taken_at": now,
    }


def list_quizzes(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return all saved quizzes along with attempt counts and best/latest score."""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT q.id, q.difficulty, q.question_count, q.engine_used,
                   q.acceptance_rate, q.generation_time_sec, q.created_at,
                   s.type AS source_type, s.title AS title,
                   s.word_count AS word_count, s.chunk_count AS chunk_count,
                   COUNT(a.id) AS attempt_count,
                   MAX(a.score) AS best_score,
                   (
                       SELECT a2.score FROM attempts a2
                       WHERE a2.quiz_id = q.id
                       ORDER BY a2.id DESC LIMIT 1
                   ) AS latest_score,
                   (
                       SELECT a3.taken_at FROM attempts a3
                       WHERE a3.quiz_id = q.id
                       ORDER BY a3.id DESC LIMIT 1
                   ) AS last_taken_at
            FROM quizzes q
            JOIN sources s ON q.source_id = s.id
            LEFT JOIN attempts a ON a.quiz_id = q.id
            GROUP BY q.id
            ORDER BY q.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_quiz_attempts(quiz_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, quiz_id, score, correct_count, total_questions, taken_at
            FROM attempts
            WHERE quiz_id = ?
            ORDER BY id DESC
            """,
            (quiz_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_quiz(quiz_id: int, db_path: Path | None = None) -> bool:
    """Delete a quiz (and orphan source if unused)."""
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT source_id FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not row:
            return False
        source_id = row["source_id"]
        conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))
        remaining = conn.execute(
            "SELECT COUNT(*) AS cnt FROM quizzes WHERE source_id = ?", (source_id,)
        ).fetchone()["cnt"]
        if remaining == 0:
            conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        return True
