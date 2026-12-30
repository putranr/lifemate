import json
import sys
import unittest
from unittest.mock import patch
import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import document_intelligence as di


class FakeAI:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def run(self, model, payload):
        self.calls.append((model, payload))
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(self.response, ensure_ascii=False)
                    }
                }
            ]
        }


class ChunkingTests(unittest.TestCase):
    def test_empty_text_returns_no_chunks(self):
        self.assertEqual(di.split_text("   "), [])

    def test_split_text_respects_maximum_size(self):
        parts = di.split_text("A" * 250, max_size=100)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(len(part) <= 100 for part in parts))

    def test_create_chunks_preserves_page_numbers(self):
        chunks = di.create_chunks([
            {"type": "page", "page": 2, "text": "Isi halaman dua"},
            {"type": "page", "page": 4, "text": "Isi halaman empat"},
        ])

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["pages"], [2, 4])
        self.assertIn("[Halaman 2 | page]", chunks[0]["text"])
        self.assertIn("[Halaman 4 | page]", chunks[0]["text"])

    def test_fallback_text_creates_section_chunks(self):
        chunks = di.create_chunks([], "Isi dokumen tanpa blok")
        self.assertEqual(len(chunks), 1)
        self.assertIn("Isi dokumen tanpa blok", chunks[0]["text"])
        self.assertEqual(chunks[0]["pages"], [])

    def test_document_over_chunk_limit_is_rejected(self):
        text = "A" * (di.MAX_DOCUMENT_CHARS + 1)
        with self.assertRaises(ValueError):
            di.create_chunks([], text)


class NormalizationTests(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            {
                "text": "[Halaman 1 | page]\nKumpulkan laporan pada 20 Desember 2026.",
                "pages": [1],
            }
        ]

    def test_valid_task_and_source_excerpt_are_preserved(self):
        data = {
            "document_title": "Tugas Pemrograman",
            "document_type": "assignment",
            "summary": "Mengerjakan laporan.",
            "main_topics": ["Pemrograman"],
            "tasks": [{
                "task_type": "assignment",
                "title": "Kumpulkan laporan",
                "description": "Buat laporan.",
                "subject": "Pemrograman",
                "deadline_date": "2026-12-20",
                "deadline_text": "20 Desember 2026",
                "priority": "high",
                "confidence": 0.95,
                "source_excerpt": "Kumpulkan laporan pada 20 Desember 2026.",
                "source_page": 1,
            }],
        }

        result = di.normalize_analysis(data, "tugas.pdf", self.chunks)
        task = result["tasks"][0]

        self.assertEqual(task["title"], "Kumpulkan laporan")
        self.assertEqual(task["deadline_date"], "2026-12-20")
        self.assertEqual(task["source_page"], 1)
        self.assertIsNotNone(task["source_excerpt"])

    def test_invalid_date_and_unverified_excerpt_are_rejected(self):
        data = {
            "tasks": [{
                "title": "Tugas A",
                "deadline_date": "31-12-2026",
                "source_excerpt": "Kalimat yang tidak ada dalam dokumen.",
                "source_page": 1,
            }]
        }

        result = di.normalize_analysis(data, "tugas.pdf", self.chunks)
        task = result["tasks"][0]

        self.assertIsNone(task["deadline_date"])
        self.assertIsNone(task["source_excerpt"])

    def test_invalid_source_page_is_rejected(self):
        data = {
            "tasks": [{
                "title": "Tugas A",
                "source_page": 99,
            }]
        }

        result = di.normalize_analysis(data, "tugas.pdf", self.chunks)
        self.assertIsNone(result["tasks"][0]["source_page"])

    def test_duplicate_tasks_are_removed(self):
        data = {
            "tasks": [
                {
                    "title": "Kumpulkan laporan",
                    "deadline_date": "2026-12-20",
                },
                {
                    "title": "Kumpulkan laporan",
                    "deadline_date": "2026-12-20",
                },
            ]
        }

        result = di.normalize_analysis(data, "tugas.pdf", self.chunks)
        self.assertEqual(len(result["tasks"]), 1)

    def test_confidence_is_clamped(self):
        data = {
            "tasks": [
                {"title": "Tugas A", "confidence": 1.5},
                {"title": "Tugas B", "confidence": -0.5},
            ]
        }

        result = di.normalize_analysis(data, "tugas.pdf", self.chunks)

        self.assertEqual(result["tasks"][0]["confidence"], 1.0)
        self.assertEqual(result["tasks"][1]["confidence"], 0.0)


class AnalyzeDocumentTests(unittest.TestCase):
    @patch.object(
        di,
        "_build_ai_input",
        side_effect=lambda messages, max_tokens: {
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "temperature": 0.0,
            "chat_template_kwargs": {
                "enable_thinking": False,
                "clear_thinking": True,
            },
        },
    )
    def test_document_analysis_calls_expected_model(self, mock_build_input):
        ai = FakeAI({
            "document_title": "Tugas Pemrograman",
            "document_type": "assignment",
            "summary": "Membuat program.",
            "main_topics": ["Python"],
            "tasks": [{
                "task_type": "assignment",
                "title": "Membuat program Python",
                "description": "Buat program sederhana.",
                "deadline_date": None,
                "deadline_text": None,
                "source_excerpt": "Buat program Python sederhana.",
                "source_page": 1,
            }],
        })

        result = asyncio.run(
            di.analyze_document(
                ai=ai,
                extracted_text="Buat program Python sederhana.",
                blocks=[{
                    "type": "page",
                    "page": 1,
                    "text": "Buat program Python sederhana.",
                }],
                filename="tugas.pdf",
                category="academic",
            )
        )

        self.assertEqual(len(ai.calls), 1)
        self.assertEqual(ai.calls[0][0], di.MODEL_ID)
        self.assertEqual(result["document_title"], "Tugas Pemrograman")
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["chunk_count"], 1)

    def test_deterministic_multi_chunk_merge_preserves_data(self):
        chunks = [
            {
                "document_title": "Laporan Praktikum",
                "document_type": "report",
                "summary": "Bagian pertama membahas jaringan.",
                "main_topics": ["Jaringan", "Server"],
                "subject_or_context": "Praktikum jaringan",
                "tasks": [{
                    "title": "Kumpulkan laporan",
                    "deadline_date": "2026-12-20",
                }],
                "important_information": ["Menggunakan Linux"],
            },
            {
                "document_title": "Laporan Praktikum",
                "document_type": "report",
                "summary": "Bagian kedua membahas keamanan.",
                "main_topics": ["Server", "Keamanan"],
                "tasks": [{
                    "title": "Kumpulkan laporan",
                    "deadline_date": "2026-12-20",
                }, {
                    "title": "Konfigurasi firewall",
                    "deadline_date": None,
                }],
                "important_information": ["Menggunakan Linux", "Uji firewall"],
            },
        ]

        merged = di._merge_chunk_results(chunks)
        self.assertIn("Bagian pertama", merged["summary"])
        self.assertIn("Bagian kedua", merged["summary"])
        self.assertEqual(
            merged["main_topics"], ["Jaringan", "Server", "Keamanan"]
        )
        self.assertEqual(len(merged["tasks"]), 3)
        self.assertEqual(
            merged["important_information"],
            ["Menggunakan Linux", "Uji firewall"],
        )

    @patch.object(
        di,
        "create_chunks",
        return_value=[
            {"text": "Bagian satu", "pages": [1]},
            {"text": "Bagian dua", "pages": [2]},
        ],
    )
    def test_multi_chunk_analysis_does_not_call_ai_for_merge(self, mock_chunks):
        ai = FakeAI({
            "document_title": "Dokumen Uji",
            "document_type": "report",
            "summary": "Isi bagian dokumen.",
            "main_topics": ["Pengujian"],
            "tasks": [],
            "important_information": [],
        })

        result = asyncio.run(
            di.analyze_document(
                ai=ai,
                extracted_text="Bagian satu. Bagian dua.",
                blocks=[],
                filename="uji.txt",
            )
        )

        self.assertEqual(len(ai.calls), 2)
        self.assertEqual(result["chunk_count"], 2)
        self.assertEqual(result["main_topics"], ["Pengujian"])

    def test_empty_document_is_rejected(self):
        ai = FakeAI({})

        with self.assertRaises(ValueError):
            asyncio.run(
                di.analyze_document(
                    ai=ai,
                    extracted_text="",
                    blocks=[],
                    filename="kosong.pdf",
                )
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)


