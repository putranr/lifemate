import asyncio
import json
import sys
import unittest

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from academic_classifier import (
    CATEGORIES,
    classify_academic_document,
    _normalize_result,
)


class FakeAI:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def run(self, model, payload):
        self.calls.append((model, payload))
        return {
            "response": json.dumps(
                self.response,
                ensure_ascii=False,
            )
        }


class AcademicClassifierTests(unittest.TestCase):

    def test_all_six_categories_are_defined(self):
        self.assertEqual(
            list(CATEGORIES.keys()),
            ["C1", "C2", "C3", "C4", "C5", "C6"],
        )

    def test_valid_classification(self):
        source = (
            "Kerjakan tugas berikut secara berkelompok "
            "dan kumpulkan laporan sebelum tanggal yang ditentukan."
        )

        result = _normalize_result({
            "category_code": "C1",
            "confidence": 0.92,
            "rationale": "Dokumen berisi instruksi tugas.",
            "evidence": [
                "Kerjakan tugas berikut secara berkelompok"
            ],
        }, source)

        self.assertEqual(result["category_code"], "C1")
        self.assertEqual(result["status"], "classified")
        self.assertEqual(len(result["evidence"]), 1)

    def test_unknown_category_is_rejected(self):
        with self.assertRaises(ValueError):
            _normalize_result({
                "category_code": "C7",
                "confidence": 0.9,
                "evidence": [],
            }, "Isi dokumen pengujian yang cukup panjang.")

    def test_low_confidence_requires_review(self):
        result = _normalize_result({
            "category_code": "C2",
            "confidence": 0.40,
            "rationale": "Bukti kurang kuat.",
            "evidence": [
                "Dokumen ini berisi hasil pengujian"
            ],
        }, "Dokumen ini berisi hasil pengujian sistem.")

        self.assertEqual(result["status"], "needs_review")

    def test_invalid_evidence_requires_review(self):
        result = _normalize_result({
            "category_code": "C1",
            "confidence": 0.95,
            "rationale": "Instruksi tugas.",
            "evidence": [
                "Kutipan yang tidak terdapat dalam sumber dokumen"
            ],
        }, "Dokumen berisi informasi akademik.")

        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["evidence"], [])

    def test_null_category_requires_review(self):
        result = _normalize_result({
            "category_code": None,
            "confidence": 0.2,
            "rationale": "Dokumen ambigu.",
            "evidence": [],
        }, "Dokumen akademik yang tidak memiliki kategori jelas.")

        self.assertEqual(result["status"], "needs_review")
        self.assertIsNone(result["category_label"])

    def test_ai_integration_with_fake_ai(self):
        source = (
            "Kerjakan tugas berikut secara berkelompok "
            "dan kumpulkan laporan sebelum tanggal yang ditentukan."
        )

        ai = FakeAI({
            "category_code": "C1",
            "confidence": 0.94,
            "rationale": "Dokumen memuat instruksi pengerjaan.",
            "evidence": [
                "Kerjakan tugas berikut secara berkelompok"
            ],
        })

        result = asyncio.run(
            classify_academic_document(ai, source)
        )

        self.assertEqual(result["category_code"], "C1")
        self.assertEqual(result["status"], "classified")
        self.assertEqual(len(ai.calls), 1)

    def test_empty_text_is_rejected(self):
        with self.assertRaises(ValueError):
            asyncio.run(
                classify_academic_document(FakeAI({}), "   ")
            )

    def test_missing_ai_is_rejected(self):
        with self.assertRaises(ValueError):
            asyncio.run(
                classify_academic_document(None, "Isi dokumen.")
            )


if __name__ == "__main__":
    unittest.main()