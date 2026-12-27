"""FastAPI backend for DIVYAM - An MCQ Generator App.

Implements all API endpoints specified in Table 7 of the project report:
- POST /quiz/pdf          Create a quiz from an uploaded PDF
- POST /quiz/youtube      Create a quiz from a YouTube video link
- GET  /quiz/{id}         Fetch questions WITHOUT answers
- POST /quiz/{id}/submit  Check answers server-side and return score & explanations

Plus supporting endpoints for History (FR7), Health status, and 1-click Sample Demo:
- GET    /health
- GET    /quizzes
- GET    /quiz/{id}/attempts
- DELETE /quiz/{id}
- POST   /quiz/sample
- GET    /sample/computer_networks_notes.pdf
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, database
from .extractor import (
    ExtractionError,
    extract_pdf_text,
    extract_youtube_transcript,
    validate_pdf_bytes,
)
from .generator import generate_mcqs
from .preprocessor import clean_text, make_chunks
from .sample_pdf import generate_sample_pdfs
from .validator import validate_and_filter

app = FastAPI(
    title="DIVYAM – MCQ Generator API",
    description="Generate multiple-choice quizzes from PDF documents and YouTube videos.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    database.init_db()
    notes_pdf = config.SAMPLE_DIR / "computer_networks_notes.pdf"
    empty_pdf = config.SAMPLE_DIR / "scanned_empty_sample.pdf"
    if not notes_pdf.exists() or not empty_pdf.exists():
        generate_sample_pdfs(config.SAMPLE_DIR)


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------

Difficulty = Literal["easy", "medium", "hard"]
EnginePref = Literal["auto", "llm", "local"]


class YouTubeQuizRequest(BaseModel):
    url: str = Field(..., min_length=5, description="YouTube video URL")
    num_questions: int = Field(default=10, ge=config.MIN_QUESTION_COUNT, le=config.MAX_QUESTION_COUNT)
    difficulty: Difficulty = Field(default="medium")
    engine: EnginePref = Field(default="auto")


class SampleQuizRequest(BaseModel):
    num_questions: int = Field(default=8, ge=config.MIN_QUESTION_COUNT, le=config.MAX_QUESTION_COUNT)
    difficulty: Difficulty = Field(default="medium")
    engine: EnginePref = Field(default="auto")


class SubmitQuizRequest(BaseModel):
    # Maps question_id (string or int serialized as string) -> selected option index (0..3) or null
    answers: dict[str, int | None] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Internal Pipeline Helper
# ---------------------------------------------------------------------------

def _run_mcq_pipeline(
    *,
    raw_text: str,
    source_type: str,
    title: str,
    source_ref: str,
    num_questions: int,
    difficulty: str,
    engine_pref: str,
    extractor_name: str,
    start_time: float,
) -> dict:
    cleaned = clean_text(raw_text)
    words = cleaned.split()
    word_count = len(words)
    if word_count < 25:
        raise HTTPException(
            status_code=422,
            detail="Extracted text is too short to generate meaningful MCQs. Please provide fuller study notes.",
        )

    chunks = make_chunks(cleaned, size=config.CHUNK_SIZE_WORDS, overlap=config.CHUNK_OVERLAP_WORDS)
    raw_candidates, engine_used, notice = generate_mcqs(
        full_text=cleaned,
        chunks=chunks,
        num_questions=num_questions,
        difficulty=difficulty,
        engine_preference=engine_pref,
    )

    validation = validate_and_filter(
        raw_candidates,
        max_questions=num_questions,
        duplicate_threshold=0.80,
        shuffle=True,
    )
    if not validation["questions"]:
        raise HTTPException(
            status_code=422,
            detail="Could not generate valid MCQs from the provided content. Try a longer text-based source.",
        )

    elapsed = time.perf_counter() - start_time
    saved = database.save_quiz_bundle(
        source_type=source_type,
        title=title,
        source_ref=source_ref,
        word_count=word_count,
        chunk_count=len(chunks),
        difficulty=difficulty,
        questions=validation["questions"],
        engine_used=engine_used,
        generated_raw=validation["generated_count"],
        valid_count=validation["valid_count"],
        acceptance_rate=validation["acceptance_rate"],
        generation_time_sec=elapsed,
    )

    saved.update(
        {
            "id": saved["quiz_id"],
            "requested_questions": num_questions,
            "rejected_invalid": validation["rejected_invalid"],
            "rejected_duplicates": validation["rejected_duplicates"],
            "extractor_used": extractor_name,
            "notice": notice,
        }
    )
    return saved


# ---------------------------------------------------------------------------
# API Endpoints (Report Table 7 + Supporting Endpoints)
# ---------------------------------------------------------------------------

@app.get("/health")
def health_check() -> dict:
    llm_provider = config.get_configured_llm_provider()
    return {
        "status": "ok",
        "app": "DIVYAM",
        "llm_configured": llm_provider is not None,
        "llm_provider": llm_provider,
        "fallback_engine": "local-nlp",
        "max_pdf_size_mb": config.MAX_PDF_SIZE_MB,
        "chunk_size_words": config.CHUNK_SIZE_WORDS,
        "chunk_overlap_words": config.CHUNK_OVERLAP_WORDS,
    }


@app.post("/quiz/pdf")
async def create_quiz_from_pdf(
    file: UploadFile = File(...),
    num_questions: int = Form(default=10, ge=config.MIN_QUESTION_COUNT, le=config.MAX_QUESTION_COUNT),
    difficulty: Difficulty = Form(default="medium"),
    engine: EnginePref = Form(default="auto"),
) -> dict:
    """Upload a PDF, extract & clean text, delete file immediately (Privacy), and generate a quiz."""
    start = time.perf_counter()
    data = await file.read()

    try:
        validate_pdf_bytes(file.filename or "", file.content_type, data, config.MAX_PDF_SIZE_BYTES)
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    temp_path = config.UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
    try:
        temp_path.write_bytes(data)
        raw_text, page_count, extractor_name = extract_pdf_text(temp_path)
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    finally:
        # Privacy guarantee (Table 2): always remove uploaded PDF after text extraction
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass

    title = Path(file.filename or "Uploaded Document.pdf").stem.replace("_", " ").replace("-", " ").strip()
    title = title or "Uploaded PDF Document"
    result = _run_mcq_pipeline(
        raw_text=raw_text,
        source_type="pdf",
        title=title,
        source_ref=f"{page_count} page(s)",
        num_questions=num_questions,
        difficulty=difficulty,
        engine_pref=engine,
        extractor_name=extractor_name,
        start_time=start,
    )
    result["page_count"] = page_count
    result["file_deleted_after_extraction"] = True
    return result


@app.post("/quiz/youtube")
def create_quiz_from_youtube(payload: YouTubeQuizRequest) -> dict:
    """Fetch a YouTube video's captions, clean & chunk them, and generate a quiz."""
    start = time.perf_counter()
    try:
        raw_text, title, video_id, extractor_name = extract_youtube_transcript(payload.url)
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return _run_mcq_pipeline(
        raw_text=raw_text,
        source_type="youtube",
        title=title,
        source_ref=f"https://www.youtube.com/watch?v={video_id}",
        num_questions=payload.num_questions,
        difficulty=payload.difficulty,
        engine_pref=payload.engine,
        extractor_name=extractor_name,
        start_time=start,
    )


@app.post("/quiz/sample")
def create_quiz_from_sample(payload: SampleQuizRequest) -> dict:
    """1-click demo endpoint using the bundled Computer Networks lecture notes PDF."""
    start = time.perf_counter()
    notes_pdf = config.SAMPLE_DIR / "computer_networks_notes.pdf"
    if not notes_pdf.exists():
        generate_sample_pdfs(config.SAMPLE_DIR)

    try:
        raw_text, page_count, extractor_name = extract_pdf_text(notes_pdf)
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    result = _run_mcq_pipeline(
        raw_text=raw_text,
        source_type="pdf",
        title="Computer Networks Lecture Notes (Sample)",
        source_ref=f"{page_count} page(s) · Built-in sample",
        num_questions=payload.num_questions,
        difficulty=payload.difficulty,
        engine_pref=payload.engine,
        extractor_name=extractor_name,
        start_time=start,
    )
    result["page_count"] = page_count
    return result


@app.get("/quiz/{quiz_id}")
def get_quiz(quiz_id: int) -> dict:
    """Return quiz metadata and questions WITHOUT correct answers or explanations."""
    quiz = database.get_quiz_without_answers(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return quiz


@app.post("/quiz/{quiz_id}/submit")
def submit_quiz(quiz_id: int, payload: SubmitQuizRequest) -> dict:
    """Grade answers on the server, record attempt in SQLite, and return full review."""
    quiz = database.get_quiz_with_answers(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    questions = quiz["questions"]
    total = len(questions)
    correct_count = 0
    skipped_count = 0
    review: list[dict] = []
    normalized_answers: dict[str, int | None] = {}

    for q in questions:
        qid_str = str(q["id"])
        selected = payload.answers.get(qid_str)
        if selected is None or isinstance(selected, bool) or not isinstance(selected, int) or selected not in range(4):
            selected = None
            skipped_count += 1
            is_correct = False
        else:
            is_correct = selected == q["answer"]
            if is_correct:
                correct_count += 1

        normalized_answers[qid_str] = selected
        review.append(
            {
                "id": q["id"],
                "question": q["question"],
                "options": q["options"],
                "selected_answer": selected,
                "correct_answer": q["answer"],
                "is_correct": is_correct,
                "skipped": selected is None,
                "explanation": q["explanation"],
            }
        )

    # Equation 1 (Report Section 5.3): Score (%) = (C / N) * 100
    score_pct = (correct_count / total * 100.0) if total > 0 else 0.0
    attempt = database.record_attempt(
        quiz_id=quiz_id,
        score=score_pct,
        correct_count=correct_count,
        total_questions=total,
        answers_map=normalized_answers,
    )

    return {
        "attempt_id": attempt["attempt_id"],
        "quiz_id": quiz_id,
        "title": quiz["title"],
        "source_type": quiz["source_type"],
        "difficulty": quiz["difficulty"],
        "engine_used": quiz["engine_used"],
        "score": round(score_pct, 2),
        "correct_count": correct_count,
        "incorrect_count": total - correct_count - skipped_count,
        "skipped_count": skipped_count,
        "total_questions": total,
        "taken_at": attempt["taken_at"],
        "review": review,
        "metrics": {
            "word_count": quiz["word_count"],
            "chunk_count": quiz["chunk_count"],
            "generated_raw": quiz["generated_raw"],
            "valid_count": quiz["valid_count"],
            "acceptance_rate": quiz["acceptance_rate"],
            "generation_time_sec": quiz["generation_time_sec"],
        },
    }


@app.get("/quizzes")
def list_all_quizzes() -> dict:
    """Return saved quiz history with attempt stats (FR7)."""
    return {"quizzes": database.list_quizzes()}


@app.get("/quiz/{quiz_id}/attempts")
def list_attempts(quiz_id: int) -> dict:
    """Return attempt history for a specific quiz."""
    quiz = database.get_quiz_without_answers(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return {"quiz_id": quiz_id, "attempts": database.get_quiz_attempts(quiz_id)}


@app.delete("/quiz/{quiz_id}")
def remove_quiz(quiz_id: int) -> dict:
    deleted = database.delete_quiz(quiz_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return {"deleted": True, "quiz_id": quiz_id}


@app.get("/sample/computer_networks_notes.pdf")
def download_sample_pdf():
    notes_pdf = config.SAMPLE_DIR / "computer_networks_notes.pdf"
    if not notes_pdf.exists():
        generate_sample_pdfs(config.SAMPLE_DIR)
    return FileResponse(
        path=notes_pdf,
        media_type="application/pdf",
        filename="computer_networks_notes.pdf",
    )


# ---------------------------------------------------------------------------
# Serve Frontend SPA & PWA Assets (Zero-CDN, 100% offline-ready)
# ---------------------------------------------------------------------------

if config.FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(config.FRONTEND_DIR)), name="static")
    icons_dir = config.FRONTEND_DIR / "icons"
    if icons_dir.exists():
        app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="icons")


@app.get("/manifest.json", include_in_schema=False)
def serve_manifest():
    manifest_file = config.FRONTEND_DIR / "manifest.json"
    if not manifest_file.exists():
        raise HTTPException(status_code=404, detail="manifest.json not found")
    return FileResponse(manifest_file, media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
def serve_service_worker():
    sw_file = config.FRONTEND_DIR / "sw.js"
    if not sw_file.exists():
        raise HTTPException(status_code=404, detail="sw.js not found")
    return FileResponse(
        sw_file,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/", include_in_schema=False)
def serve_index():
    index_file = config.FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse({"message": "DIVYAM API is running. Visit /docs for Swagger UI."})
