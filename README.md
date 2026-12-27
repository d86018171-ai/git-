# DIVYAM – An MCQ Generator App for PDF Documents and YouTube Videos

> **B.Tech Mini Project (Information Technology)**
> - **Submitted by:** Divyansh (Roll No. 25625)
> - **Supervisor:** Prof. Sandhya Soni
> - **Institution:** Kamla Nehru Institute of Technology, Sultanpur (AKTU 2026–2027)

---

## Project Structure

```text
divyam/
├── backend/
│   ├── config.py          # Server settings, upload limits & .env loader
│   ├── database.py        # SQLite schema (Table 6: sources, quizzes, questions, attempts)
│   ├── extractor.py       # Input validation, PDF reader (PyMuPDF/pypdf) & YouTube transcripts
│   ├── preprocessor.py    # Text cleaning + make_chunks(size=800, overlap=80)
│   ├── generator.py       # Server-side LLM API (Gemini/Groq/OpenAI) + Offline Local NLP Engine
│   ├── validator.py       # is_valid(q), near-duplicate removal, option shuffling & acceptance rate
│   ├── sample_pdf.py      # Generates sample PDFs for demo & scanned-PDF testing
│   └── main.py            # FastAPI endpoints (Table 7) + serves frontend SPA
├── frontend/
│   ├── index.html         # 3-screen UI (Create Quiz, Quiz, Result) + History + Pipeline
│   ├── styles.css         # Responsive, zero-dependency stylesheet (desktop & mobile)
│   └── app.js             # Interactive SPA logic with keyboard shortcuts & live timer
├── sample_data/
│   ├── computer_networks_notes.pdf   # Built-in 2-page demo PDF
│   └── scanned_empty_sample.pdf      # Empty-text PDF for Test Case 3
├── tests/
│   └── test_divyam.py     # Automated tests covering all 10 cases in Table 8
├── .env.example           # Optional server-side LLM API key template
├── requirements.txt
└── run_divyam.bat         # 1-click Windows launcher for viva demo
```

---

## Quick Start (How to Run for Your Professor)

### Option A — 1-Click Launch (Windows)
Double-click **`run_divyam.bat`**. It starts the FastAPI server and opens `http://127.0.0.1:8000` in your browser.

### Option B — Terminal
```powershell
cd divyam
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Open:
- **Web App:** `http://127.0.0.1:8000`
- **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`

---

## Demo Walkthrough (2 Minutes)
1. Click **"⚡ 1-Click Sample Quiz"** on the Home screen (or upload any text-based `.pdf` file, such as `sample_data/computer_networks_notes.pdf`).
2. Show the **Quiz Screen**: progress bar, timer, single-question vs **Show All** view, keyboard shortcuts (`1–4` and `←/→`), and mention that `GET /quiz/{id}` **does not send answers** to the browser.
3. Click **Submit Quiz** to show server-side grading, score ring (`Score (%) = (C / N) × 100`), **Pipeline Metrics** (`Words`, `Chunks`, `Acceptance Rate`, `Generation Time`), and question-wise explanations.
4. Open the **History** tab to show SQLite persistence, **Retake**, and **Attempt Log**.
5. Open the **Pipeline** tab (and `/docs`) to walk Prof. Sandhya Soni through the architecture, database tables, and API endpoints.
6. Optionally test error handling by uploading `sample_data/scanned_empty_sample.pdf` (shows clear "no readable text" message) or pasting an invalid YouTube link.

---

## Enabling Remote LLM API (Optional)
Without any API key, DIVYAM works 100% offline using its built-in **Local NLP Engine** so demos never fail.
To use a remote LLM (Gemini, Groq, or OpenAI):
1. Copy `.env.example` to `.env`.
2. Add your `GEMINI_API_KEY` (or `GROQ_API_KEY` / `OPENAI_API_KEY`).
3. Restart the server — the top-right status pill will automatically change to **LLM: gemini / groq / openai**.

---

## Report Alignment Checklist
- **Table 1 (FR1–FR7):** PDF upload & validation, YouTube transcript, count & difficulty settings, MCQ generation, quiz UI, scoring & explanations, SQLite history — all implemented.
- **Table 2 (NFRs):** Server-side API keys, uploaded PDF deleted immediately after extraction (`finally: unlink`), clear error messages, modular separation, responsive mobile layout.
- **Table 6 (Database):** `sources`, `quizzes`, `questions`, `attempts`.
- **Table 7 (API):** `POST /quiz/pdf`, `POST /quiz/youtube`, `GET /quiz/{id}`, `POST /quiz/{id}/submit`.
- **Section 4.6 (Core Code):** `make_chunks(text, size=800, overlap=80)` and `is_valid(q)`.
- **Section 5.3 (Equations):** Eq. 1 (Score %), Eq. 2 (Acceptance rate), Eq. 3 (`ceil(W / (S - O))`), Eq. 4 (Generation time).
- **Table 8 (Test Cases 1–10):** Verified via `python -m unittest tests/test_divyam.py -v`.

---

## Running Automated Tests
```powershell
cd divyam
python -m unittest tests/test_divyam.py -v
```
