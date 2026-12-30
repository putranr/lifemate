import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from document_intelligence_store import persist_document_analysis


class FakeCursor:
    def __init__(self, existing_rows=None, document_update_rowcount=1):
        self.existing_rows = existing_rows or []
        self.document_update_rowcount = document_update_rowcount
        self.rowcount = 0
        self.executed = []
        self._fetch_result = []

    def execute(self, sql, params=None):
        normalized = " ".join(sql.split())
        self.executed.append((normalized, params))

        if "SELECT" in normalized and "FROM public.document_tasks" in normalized:
            self._fetch_result = self.existing_rows
            self.rowcount = len(self.existing_rows)

        elif "UPDATE public.documents" in normalized:
            self.rowcount = self.document_update_rowcount

        else:
            self.rowcount = 1

    def fetchall(self):
        return self._fetch_result


def make_analysis(title="Kumpulkan laporan"):
    return {
        "summary": "Dokumen berisi tugas akademik.",
        "tasks": [{
            "task_type": "assignment",
            "title": title,
            "description": "Menyusun laporan.",
            "subject": "Pemrograman",
            "deadline_date": "2026-12-30",
            "deadline_text": "30 Desember 2026",
            "priority": "normal",
            "confidence": 0.9,
            "source_excerpt": "Kumpulkan laporan paling lambat 30 Desember.",
            "source_page": 1,
        }],
    }


class DocumentIntelligenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.document_id = "11111111-1111-4111-8111-111111111111"
        self.user_id = "22222222-2222-4222-8222-222222222222"
        self.extraction_data = {
            "file_type": "pdf",
            "extraction_status": "success",
            "ocr_pages": [1],
            "digital_pages": [],
        }

    def test_new_task_is_inserted(self):
        cursor = FakeCursor()

        result = persist_document_analysis(
            cursor=cursor,
            document_id=self.document_id,
            user_id=self.user_id,
            extracted_text="Teks hasil OCR.",
            page_count=1,
            extraction_data=self.extraction_data,
            analysis=make_analysis(),
        )

        insert_calls = [
            item for item in cursor.executed
            if "INSERT INTO public.document_tasks" in item[0]
        ]

        self.assertEqual(len(insert_calls), 1)
        self.assertEqual(result["tasks_inserted"], 1)
        self.assertEqual(result["tasks_updated"], 0)
        self.assertEqual(insert_calls[0][1][1], self.user_id)
        self.assertIn("'pending'", insert_calls[0][0])

    def test_existing_task_is_updated_without_resetting_status(self):
        existing_rows = [(
            "33333333-3333-4333-8333-333333333333",
            "assignment",
            "Kumpulkan laporan",
            "2026-12-30",
            "30 Desember 2026",
            "completed",
        )]

        cursor = FakeCursor(existing_rows=existing_rows)

        result = persist_document_analysis(
            cursor=cursor,
            document_id=self.document_id,
            user_id=self.user_id,
            extracted_text="Teks hasil OCR terbaru.",
            page_count=1,
            extraction_data=self.extraction_data,
            analysis=make_analysis(),
        )

        update_calls = [
            item for item in cursor.executed
            if "UPDATE public.document_tasks" in item[0]
        ]

        insert_calls = [
            item for item in cursor.executed
            if "INSERT INTO public.document_tasks" in item[0]
        ]

        self.assertEqual(len(update_calls), 1)
        self.assertEqual(len(insert_calls), 0)
        self.assertEqual(result["tasks_inserted"], 0)
        self.assertEqual(result["tasks_updated"], 1)

        update_sql = update_calls[0][0].upper()
        self.assertNotIn("STATUS =", update_sql)

    def test_document_is_marked_ready(self):
        cursor = FakeCursor()

        persist_document_analysis(
            cursor=cursor,
            document_id=self.document_id,
            user_id=self.user_id,
            extracted_text="Teks hasil OCR.",
            page_count=1,
            extraction_data=self.extraction_data,
            analysis=make_analysis(),
        )

        document_updates = [
            item for item in cursor.executed
            if "UPDATE public.documents" in item[0]
        ]

        self.assertEqual(len(document_updates), 1)
        self.assertIn("PROCESSING_STATUS = 'READY'", document_updates[0][0].upper())
        self.assertEqual(document_updates[0][1][-1], self.user_id)

    def test_document_update_failure_raises_error(self):
        cursor = FakeCursor(document_update_rowcount=0)

        with self.assertRaisesRegex(
            RuntimeError,
            "Hasil analisis dokumen gagal disimpan",
        ):
            persist_document_analysis(
                cursor=cursor,
                document_id=self.document_id,
                user_id=self.user_id,
                extracted_text="Teks hasil OCR.",
                page_count=1,
                extraction_data=self.extraction_data,
                analysis=make_analysis(),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
