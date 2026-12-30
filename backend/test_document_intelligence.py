import asyncio
import json
import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from document_intelligence import (
    CHUNK_SIZE,
    MAX_DOCUMENT_CHARS,
    analyze_document,
    create_chunks,
    normalize_analysis,
    split_text,
)


class MockAI:
    def __init__(self, task_result=None):
        self.calls = []
        self.task_result = task_result or {}

    async def run(self, model, payload):
        self.calls.append((model, payload))

        messages = payload["messages"]
        prompt = messages[-1]["content"]

        result = {
            "document_title": "Dokumen Pengujian",
            "document_type": "academic",
            "summary": "Dokumen membahas tugas akademik.",
            "main_topics": ["Pemrograman"],
            "subject_or_context": "Akademik",
            "tasks": self.task_result.get("tasks", []),
            "important_information": [],
        }

        return {
            "response": json.dumps(result, ensure_ascii=False)
        }


class DocumentIntelligenceTests(unittest.TestCase):

    def test_split_text_respects_limit(self):
        source = ("Paragraf pengujian.\n" * 500).strip()
        chunks = split_text(source, max_size=500)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 500 for c in chunks))
        self.assertEqual(
            "".join(chunks).replace("\n", ""),
            source.replace("\n", ""),
        )

    def test_create_chunks_preserves_page(self):
        blocks = [
            {
                "type": "page",
                "page": 1,
                "text": "Isi halaman pertama.",
            },
            {
                "type": "page",
                "page": 2,
                "text": "Isi halaman kedua.",
            },
        ]

        chunks = create_chunks(blocks)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["pages"], [1, 2])
        self.assertIn("[Halaman 1", chunks[0]["text"])
        self.assertIn("[Halaman 2", chunks[0]["text"])

    def test_normalization_rejects_invalid_fields(self):
        source = (
            "Kerjakan laporan pemrograman. "
            "Deadline: 31 Desember 2026."
        )

        chunks = [
            {
                "text": source,
                "pages": [1],
            }
        ]

        result = normalize_analysis(
            {
                "document_title": "  Tugas Kuliah  ",
                "summary": "Ringkasan.",
                "main_topics": ["Pemrograman", "Pemrograman"],
                "tasks": [
                    {
                        "task_type": "invalid",
                        "title": "Kerjakan laporan pemrograman",
                        "description": "Laporan.",
                        "deadline_date": "tanggal-tidak-valid",
                        "deadline_text": "31 Desember 2026",
                        "priority": "urgent",
                        "confidence": 9,
                        "source_excerpt": "Kutipan yang tidak ada.",
                        "source_page": 99,
                    },
                    {
                        "task_type": "assignment",
                        "title": "Kerjakan laporan pemrograman",
                        "deadline_text": "31 Desember 2026",
                    },
                ],
            },
            "tugas.pdf",
            chunks,
        )

        self.assertEqual(result["document_title"], "Tugas Kuliah")
        self.assertEqual(result["main_topics"], ["Pemrograman"])
        self.assertEqual(len(result["tasks"]), 1)

        task = result["tasks"][0]

        self.assertEqual(task["task_type"], "other")
        self.assertIsNone(task["deadline_date"])
        self.assertEqual(task["priority"], "normal")
        self.assertEqual(task["confidence"], 1.0)
        self.assertIsNone(task["source_excerpt"])
        self.assertIsNone(task["source_page"])

    def test_single_chunk_analysis(self):
        async def run():
            source = (
                "Kumpulkan laporan proyek paling lambat "
                "20 Desember 2026."
            )

            ai = MockAI({
                "tasks": [{
                    "task_type": "assignment",
                    "title": "Kumpulkan laporan proyek",
                    "description": "Mengumpulkan laporan proyek.",
                    "subject": "Pemrograman Web",
                    "deadline_date": "2026-12-20",
                    "deadline_text": "20 Desember 2026",
                    "priority": "high",
                    "confidence": 0.95,
                    "source_excerpt": (
                        "Kumpulkan laporan proyek paling lambat "
                        "20 Desember 2026."
                    ),
                    "source_page": 1,
                }]
            })

            result = await analyze_document(
                ai=ai,
                extracted_text=source,
                blocks=[{
                    "type": "page",
                    "page": 1,
                    "text": source,
                }],
                filename="tugas.pdf",
                category="study",
            )

            self.assertEqual(len(ai.calls), 1)
            self.assertEqual(result["chunk_count"], 1)
            self.assertEqual(len(result["tasks"]), 1)
            self.assertEqual(
                result["tasks"][0]["deadline_date"],
                "2026-12-20",
            )
            self.assertEqual(
                result["tasks"][0]["source_page"],
                1,
            )

        asyncio.run(run())

    def test_multi_chunk_analysis(self):
        async def run():
            source = "DATA PENGUJIAN\n" + ("Isi dokumen panjang. " * 700)

            ai = MockAI()

            result = await analyze_document(
                ai=ai,
                extracted_text=source,
                blocks=[{
                    "type": "page",
                    "page": 1,
                    "text": source,
                }],
                filename="dokumen-panjang.pdf",
                category="study",
            )

            self.assertGreater(result["chunk_count"], 1)
            self.assertEqual(
                len(ai.calls),
                result["chunk_count"],
            )
            self.assertTrue(result["summary"])

        asyncio.run(run())

    def test_empty_document_rejected(self):
        async def run():
            ai = MockAI()

            with self.assertRaises(ValueError):
                await analyze_document(
                    ai=ai,
                    extracted_text="",
                    blocks=[],
                    filename="kosong.txt",
                )

            self.assertEqual(len(ai.calls), 0)

        asyncio.run(run())

    def test_document_size_limit(self):
        async def run():
            ai = MockAI()
            source = "A" * (MAX_DOCUMENT_CHARS + 1)

            with self.assertRaises(ValueError):
                await analyze_document(
                    ai=ai,
                    extracted_text=source,
                    blocks=[{
                        "type": "paragraph",
                        "text": source,
                    }],
                    filename="terlalu-panjang.txt",
                )

            self.assertEqual(len(ai.calls), 0)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
