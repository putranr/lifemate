import sys
import json
import unittest

from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent / "src"))

from document_intelligence_store import persist_document_analysis


DOCUMENT_ID = "11111111-1111-4111-8111-111111111111"
USER_ID = "00000000-0000-4000-8000-000000000001"


class MockCursor:
    def __init__(self, existing_rows=None):
        self.existing_rows = existing_rows or []
        self.executed = []
        self.rowcount = 1

    def execute(self, query, params=None):
        self.executed.append((query, params))

        if "SELECT" in query and "document_tasks" in query:
            self.rowcount = len(self.existing_rows)

        else:
            self.rowcount = 1

    def fetchall(self):
        return list(self.existing_rows)


def make_task():
    return {
        "task_type": "assignment",
        "title": "Kumpulkan laporan proyek",
        "description": "Mengumpulkan laporan.",
        "subject": "Pemrograman Web",
        "deadline_date": "2026-12-20",
        "deadline_text": "20 Desember 2026",
        "priority": "high",
        "confidence": 0.95,
        "source_excerpt": "Kumpulkan laporan proyek.",
        "source_page": 1,
    }


def make_analysis(tasks=None):
    return {
        "summary": "Ringkasan dokumen.",
        "tasks": tasks if tasks is not None else [make_task()],
    }


class StorageTests(unittest.TestCase):

    def test_new_task_and_document_are_saved(self):
        cursor = MockCursor()

        result = persist_document_analysis(
            cursor,
            DOCUMENT_ID,
            USER_ID,
            "Isi dokumen.",
            2,
            {"file_type": "pdf"},
            make_analysis(),
        )

        self.assertEqual(result["tasks_inserted"], 1)
        self.assertEqual(result["tasks_updated"], 0)

        queries = "\n".join(q for q, _ in cursor.executed)

        self.assertIn("INSERT INTO public.document_tasks", queries)
        self.assertIn("UPDATE public.documents", queries)

    def test_existing_completed_task_is_updated_not_duplicated(self):
        cursor = MockCursor([
            (
                "22222222-2222-4222-8222-222222222222",
                "assignment",
                "Kumpulkan laporan proyek",
                date(2026, 12, 20),
                "20 Desember 2026",
                "completed",
            )
        ])

        result = persist_document_analysis(
            cursor,
            DOCUMENT_ID,
            USER_ID,
            "Isi dokumen.",
            2,
            {"file_type": "pdf"},
            make_analysis(),
        )

        self.assertEqual(result["tasks_inserted"], 0)
        self.assertEqual(result["tasks_updated"], 1)

        queries = "\n".join(q for q, _ in cursor.executed)

        self.assertIn("UPDATE public.document_tasks", queries)
        self.assertNotIn("INSERT INTO public.document_tasks", queries)

        update_query = next(
            q for q, _ in cursor.executed
            if "UPDATE public.document_tasks" in q
        )

        self.assertNotIn("status =", update_query)

    def test_document_saved_when_no_tasks_detected(self):
        cursor = MockCursor()

        result = persist_document_analysis(
            cursor,
            DOCUMENT_ID,
            USER_ID,
            "Isi dokumen.",
            1,
            {"file_type": "txt"},
            make_analysis([]),
        )

        self.assertEqual(result["tasks_inserted"], 0)
        self.assertEqual(result["tasks_updated"], 0)

        queries = "\n".join(q for q, _ in cursor.executed)

        self.assertNotIn("INSERT INTO public.document_tasks", queries)
        self.assertIn("UPDATE public.documents", queries)


    def test_academic_classification_is_preserved_in_extraction_data(self):
        cursor = MockCursor()

        extraction_data = {
            "file_type": "pdf",
            "extraction_status": "success",
            "academic_classification": {
                "category_code": "C1",
                "category_label": "Tugas dan instruksi akademik",
                "status": "classified",
                "confidence": 0.95,
                "rationale": "Dokumen berisi instruksi tugas.",
                "evidence": ["Kerjakan tugas berikut."]
            }
        }

        persist_document_analysis(
            cursor,
            DOCUMENT_ID,
            USER_ID,
            "Kerjakan tugas berikut.",
            2,
            extraction_data,
            make_analysis([])
        )

        update = next(
            (params for query, params in cursor.executed
             if "UPDATE public.documents" in query),
            None
        )

        self.assertIsNotNone(update)

        saved_data = json.loads(update[2])

        self.assertEqual(saved_data["file_type"], "pdf")
        self.assertEqual(
            saved_data["academic_classification"]["category_code"],
            "C1"
        )
        self.assertEqual(
            saved_data["academic_classification"]["confidence"],
            0.95
        )
        self.assertEqual(
            saved_data["academic_classification"]["evidence"],
            ["Kerjakan tugas berikut."]
        )



if __name__ == "__main__":
    unittest.main(verbosity=2)
