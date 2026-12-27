"""Automated test suite covering ALL 10 test cases from Table 8 of the DIVYAM report.

Run from inside `divyam/`:
    python -m unittest tests/test_divyam.py -v
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import config, database
from backend.extractor import ExtractionError
from backend.main import app
from backend.preprocessor import clean_text, estimate_chunk_count, make_chunks
from backend.sample_pdf import generate_sample_pdfs
from backend.validator import is_valid, validate_and_filter


class DivyamPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp_path = Path(cls.tmpdir.name)
        cls.test_db = cls.tmp_path / "test_divyam.db"
        cls.notes_pdf, cls.empty_pdf = generate_sample_pdfs(cls.tmp_path / "samples")

        cls._db_patch = patch.object(database, "DB_PATH", cls.test_db)
        cls._config_db_patch = patch.object(config, "DB_PATH", cls.test_db)
        cls._sample_patch = patch.object(config, "SAMPLE_DIR", cls.tmp_path / "samples")
        cls._upload_patch = patch.object(config, "UPLOAD_DIR", cls.tmp_path / "uploads")
        (cls.tmp_path / "uploads").mkdir(parents=True, exist_ok=True)

        cls._db_patch.start()
        cls._config_db_patch.start()
        cls._sample_patch.start()
        cls._upload_patch.start()
        database.init_db(cls.test_db)

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._db_patch.stop()
        cls._config_db_patch.stop()
        cls._sample_patch.stop()
        cls._upload_patch.stop()
        cls.tmpdir.cleanup()

    # ------------------------------------------------------------------
    # Test Case 1: Text-based PDF -> Quiz is generated (plus privacy check!)
    # ------------------------------------------------------------------
    def test_01_text_based_pdf_generates_quiz_and_deletes_file(self) -> None:
        pdf_bytes = self.notes_pdf.read_bytes()
        resp = self.client.post(
            "/quiz/pdf",
            files={"file": ("computer_networks_notes.pdf", pdf_bytes, "application/pdf")},
            data={"num_questions": "6", "difficulty": "medium", "engine": "local"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["source_type"], "pdf")
        self.assertEqual(data["question_count"], 6)
        self.assertTrue(data["file_deleted_after_extraction"])
        # Privacy guarantee (Table 2): temp upload directory must be empty
        self.assertEqual(list((self.tmp_path / "uploads").iterdir()), [])

        # Verify GET /quiz/{id} hides answers and explanations
        quiz_resp = self.client.get(f"/quiz/{data['quiz_id']}")
        self.assertEqual(quiz_resp.status_code, 200)
        quiz = quiz_resp.json()
        self.assertEqual(len(quiz["questions"]), 6)
        for q in quiz["questions"]:
            self.assertNotIn("answer", q)
            self.assertNotIn("explanation", q)
            self.assertEqual(len(q["options"]), 4)

    # ------------------------------------------------------------------
    # Test Case 2: Non-PDF file -> File is rejected
    # ------------------------------------------------------------------
    def test_02_non_pdf_file_rejected(self) -> None:
        resp = self.client.post(
            "/quiz/pdf",
            files={"file": ("notes.txt", b"just plain text", "text/plain")},
            data={"num_questions": "5", "difficulty": "easy"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("pdf", resp.json()["detail"].lower())

        # Also reject spoofed extension with non-PDF bytes
        resp2 = self.client.post(
            "/quiz/pdf",
            files={"file": ("fake.pdf", b"not actually a pdf file", "application/pdf")},
            data={"num_questions": "5", "difficulty": "easy"},
        )
        self.assertEqual(resp2.status_code, 400)

    # ------------------------------------------------------------------
    # Test Case 3: Scanned PDF without text -> Message: no readable text
    # ------------------------------------------------------------------
    def test_03_scanned_pdf_without_text_returns_clear_message(self) -> None:
        resp = self.client.post(
            "/quiz/pdf",
            files={"file": ("scanned_empty_sample.pdf", self.empty_pdf.read_bytes(), "application/pdf")},
            data={"num_questions": "5", "difficulty": "medium"},
        )
        self.assertEqual(resp.status_code, 422)
        self.assertIn("no readable text", resp.json()["detail"].lower())

    # ------------------------------------------------------------------
    # Test Case 4: Video with captions -> Quiz is generated (mocked transcript)
    # ------------------------------------------------------------------
    def test_04_youtube_video_with_captions_generates_quiz(self) -> None:
        sample_transcript = (
            "[Music] Welcome to this computer networks lecture. "
            "Transmission Control Protocol (TCP) provides reliable, ordered delivery of data "
            "using sequence numbers, acknowledgements, and retransmission. "
            "User Datagram Protocol (UDP) provides connectionless best-effort delivery with low latency. "
            "Domain Name System (DNS) translates domain names into IP addresses using port 53. "
            "Hypertext Transfer Protocol (HTTP) operates over TCP on port 80 for web pages. "
            "HTTPS secures HTTP traffic using Transport Layer Security (TLS) on port 443. "
            "Internet Control Message Protocol (ICMP) supports diagnostic tools such as ping. "
            "Address Resolution Protocol (ARP) maps an IP address to a physical MAC address. [Applause]"
        )
        with patch(
            "backend.main.extract_youtube_transcript",
            return_value=(sample_transcript, "Networking Crash Course", "abc123DEF45", "youtube-transcript-api"),
        ):
            resp = self.client.post(
                "/quiz/youtube",
                json={
                    "url": "https://www.youtube.com/watch?v=abc123DEF45",
                    "num_questions": 5,
                    "difficulty": "easy",
                    "engine": "local",
                },
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["source_type"], "youtube")
        self.assertEqual(data["title"], "Networking Crash Course")
        self.assertEqual(data["question_count"], 5)

    # ------------------------------------------------------------------
    # Test Case 5: Video without captions -> Clear error message
    # ------------------------------------------------------------------
    def test_05_youtube_video_without_captions_returns_clear_error(self) -> None:
        with patch(
            "backend.main.extract_youtube_transcript",
            side_effect=ExtractionError(
                "No captions or transcript are available for this YouTube video.",
                status_code=422,
            ),
        ):
            resp = self.client.post(
                "/quiz/youtube",
                json={"url": "https://www.youtube.com/watch?v=abc123DEF45", "num_questions": 5},
            )
        self.assertEqual(resp.status_code, 422)
        self.assertIn("caption", resp.json()["detail"].lower())

    # ------------------------------------------------------------------
    # Test Case 6: Invalid link -> Link is rejected
    # ------------------------------------------------------------------
    def test_06_invalid_youtube_link_rejected(self) -> None:
        for bad_url in [
            "https://example.com/watch?v=abc123DEF45",
            "not-a-valid-url",
            "https://www.youtube.com/watch?v=short",
        ]:
            resp = self.client.post(
                "/quiz/youtube",
                json={"url": bad_url, "num_questions": 5},
            )
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {bad_url}")

    # ------------------------------------------------------------------
    # Test Case 7: Very long document -> Text processed in chunks (Eq. 3)
    # ------------------------------------------------------------------
    def test_07_very_long_document_chunked_per_equation_3(self) -> None:
        long_text = " ".join(["network"] * 6000)
        chunks = make_chunks(long_text, size=800, overlap=80)
        expected = math.ceil(6000 / (800 - 80))  # 9 chunks per Section 5.3 example!
        self.assertEqual(expected, 9)
        self.assertEqual(len(chunks), expected)
        self.assertEqual(estimate_chunk_count(6000, size=800, overlap=80), 9)
        self.assertEqual(len(chunks[0].split()), 800)

        # Clean repeated headers & caption noise
        noisy = "Header Line\n1\n[Music] Hello   world\nHeader Line\n2\nHeader Line\nPage 3 of 10"
        cleaned = clean_text(noisy)
        self.assertNotIn("Header Line", cleaned)
        self.assertNotIn("[Music]", cleaned)
        self.assertNotIn("Page 3 of 10", cleaned)

    # ------------------------------------------------------------------
    # Test Case 8: Duplicate / malformed questions -> Removed & validated (Eq. 2)
    # ------------------------------------------------------------------
    def test_08_duplicate_and_malformed_questions_filtered(self) -> None:
        raw = [
            {
                "question": "Which protocol provides reliable, ordered delivery of data?",
                "options": ["UDP", "TCP", "IP", "ICMP"],
                "answer": 1,
                "explanation": "TCP uses sequence numbers and acknowledgements.",
            },
            # Near-duplicate statement
            {
                "question": "Which protocol provides reliable ordered delivery of data?",
                "options": ["UDP", "TCP", "IP", "ARP"],
                "answer": 1,
                "explanation": "TCP ensures reliability.",
            },
            # Duplicate option -> invalid
            {
                "question": "What port does HTTP use?",
                "options": ["80", "80", "443", "22"],
                "answer": 0,
                "explanation": "HTTP uses port 80.",
            },
            # Missing explanation -> invalid
            {
                "question": "What port does SSH use?",
                "options": ["21", "22", "23", "25"],
                "answer": 1,
                "explanation": "",
            },
            # Valid second question
            {
                "question": "Which protocol translates domain names to IP addresses?",
                "options": ["DNS", "SMTP", "ICMP", "FTP"],
                "answer": 0,
                "explanation": "DNS resolves hostnames into IP addresses.",
            },
        ]
        self.assertTrue(is_valid(raw[0]))
        self.assertFalse(is_valid(raw[2]))
        self.assertFalse(is_valid(raw[3]))

        result = validate_and_filter(raw, seed=1)
        self.assertEqual(result["generated_count"], 5)
        self.assertEqual(result["valid_count"], 2)
        self.assertEqual(result["rejected_invalid"], 2)
        self.assertEqual(result["rejected_duplicates"], 1)
        self.assertAlmostEqual(result["acceptance_rate"], 40.0)

    # ------------------------------------------------------------------
    # Test Case 9: Submit all correct -> Score is 100%
    # ------------------------------------------------------------------
    def test_09_submit_all_correct_gives_100_percent(self) -> None:
        sample = self.client.post(
            "/quiz/sample",
            json={"num_questions": 5, "difficulty": "medium", "engine": "local"},
        )
        self.assertEqual(sample.status_code, 200)
        quiz_id = sample.json()["quiz_id"]

        internal = database.get_quiz_with_answers(quiz_id, self.test_db)
        perfect_answers = {str(q["id"]): q["answer"] for q in internal["questions"]}

        sub = self.client.post(f"/quiz/{quiz_id}/submit", json={"answers": perfect_answers})
        self.assertEqual(sub.status_code, 200)
        body = sub.json()
        self.assertEqual(body["score"], 100.0)
        self.assertEqual(body["correct_count"], 5)
        self.assertEqual(body["incorrect_count"], 0)
        self.assertEqual(body["skipped_count"], 0)

    # ------------------------------------------------------------------
    # Test Case 10: Leave answers blank -> Counted as not correct
    # ------------------------------------------------------------------
    def test_10_leave_answers_blank_counted_incorrect(self) -> None:
        sample = self.client.post(
            "/quiz/sample",
            json={"num_questions": 4, "difficulty": "easy", "engine": "local"},
        )
        self.assertEqual(sample.status_code, 200)
        quiz_id = sample.json()["quiz_id"]

        sub = self.client.post(f"/quiz/{quiz_id}/submit", json={"answers": {}})
        self.assertEqual(sub.status_code, 200)
        body = sub.json()
        self.assertEqual(body["score"], 0.0)
        self.assertEqual(body["correct_count"], 0)
        self.assertEqual(body["skipped_count"], 4)
        for item in body["review"]:
            self.assertFalse(item["is_correct"])
            self.assertTrue(item["skipped"])

        # Also verify History & Delete endpoints work
        hist = self.client.get("/quizzes")
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["quizzes"]), 1)

        attempts = self.client.get(f"/quiz/{quiz_id}/attempts")
        self.assertEqual(attempts.status_code, 200)
        self.assertEqual(len(attempts.json()["attempts"]), 1)

        deleted = self.client.delete(f"/quiz/{quiz_id}")
        self.assertEqual(deleted.status_code, 200)


if __name__ == "__main__":
    unittest.main()
