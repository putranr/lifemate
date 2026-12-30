import sys
import unittest
import uuid

from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from document_intelligence_store import persist_document_analysis


DOCUMENT_ID = "11111111-1111-4111-8111-111111111111"
USER_ID = "00000000-0000-4000-8000-000000000001"


def make_analysis():
    return {
        "summary": "Ringkasan laporan proyek.",
        "tasks": [{
            "task_type": "assignment",
            "title": "Kumpulkan laporan proyek",
            "description": "Mengumpulkan laporan proyek.",
            "subject": "Pemrograman Web",
            "deadline_date": "2026-12-20",
            "deadline_text": "20 Desember 2026",
            "priority": "high",
            "confidence": 0.95,
            "source_excerpt": "Kumpulkan laporan proyek.",
            "source_page": 1,
        }],
    }


class InMemoryDB:
    def __init__(self):
        self.tasks = []
        self.document_updates = 0


class StatefulCursor:
    def __init__(self, database):
        self.database = database
        self.rowcount = 0
        self.result = []

    def execute(self, query, params=None):
        normalized = " ".join(query.split()).lower()

        if normalized.startswith("select") and "document_tasks" in normalized:
            self.result = [
                (
                    task["id"],
                    task["task_type"],
                    task["title"],
                    task["deadline_date"],
                    task["deadline_text"],
                    task["status"],
                )
                for task in self.database.tasks
            ]
            self.rowcount = len(self.result)

        elif normalized.startswith("insert into public.document_tasks"):
            self.database.tasks.append({
                "id": str(uuid.uuid4()),
                "task_type": params[2],
                "title": params[3],
                "description": params[4],
                "subject": params[5],
                "deadline_date": params[6],
                "deadline_text": params[7],
                "priority": params[8],
                "status": "pending",
                "confidence": params[9],
                "source_excerpt": params[10],
                "source_page": params[11],
            })
            self.rowcount = 1

        elif normalized.startswith("update public.document_tasks"):
            task_id = params[9]
            task = next(
                item for item in self.database.tasks
                if item["id"] == task_id
            )

            task.update({
                "task_type": params[0],
                "description": params[1],
                "subject": params[2],
                "deadline_date": params[3],
                "deadline_text": params[4],
                "priority": params[5],
                "confidence": params[6],
                "source_excerpt": params[7],
                "source_page": params[8],
            })

            # Status sengaja tidak disentuh.
            self.rowcount = 1

        elif normalized.startswith("update public.documents"):
            self.database.document_updates += 1
            self.rowcount = 1

        else:
            raise AssertionError(
                f"SQL tidak terduga: {normalized}"
            )

    def fetchall(self):
        return self.result

    def close(self):
        pass


class ReprocessingTests(unittest.TestCase):

    def test_reprocessing_does_not_duplicate_task(self):
        database = InMemoryDB()
        analysis = make_analysis()

        def process_again():
            cursor = StatefulCursor(database)
            result = persist_document_analysis(
                cursor=cursor,
                document_id=DOCUMENT_ID,
                user_id=USER_ID,
                extracted_text="Isi laporan proyek.",
                page_count=1,
                extraction_data={"file_type": "pdf"},
                analysis=analysis,
            )
            return result

        # Pemrosesan pertama.
        first = process_again()

        self.assertEqual(first["tasks_inserted"], 1)
        self.assertEqual(first["tasks_updated"], 0)
        self.assertEqual(len(database.tasks), 1)
        self.assertEqual(database.tasks[0]["status"], "pending")

        # Pengguna menyelesaikan tugas sebelum dokumen diproses ulang.
        database.tasks[0]["status"] = "completed"

        # Pemrosesan kedua dengan hasil AI yang sama.
        second = process_again()

        self.assertEqual(second["tasks_inserted"], 0)
        self.assertEqual(second["tasks_updated"], 1)
        self.assertEqual(len(database.tasks), 1)

        # Status selesai tidak boleh diubah oleh AI.
        self.assertEqual(database.tasks[0]["status"], "completed")

        self.assertEqual(database.document_updates, 2)

    def test_reprocessing_preserves_cancelled_task(self):
        database = InMemoryDB()
        database.tasks.append({
            "id": str(uuid.uuid4()),
            "task_type": "assignment",
            "title": "Kumpulkan laporan proyek",
            "deadline_date": "2026-12-20",
            "deadline_text": "20 Desember 2026",
            "status": "cancelled",
            "description": "",
            "subject": None,
            "priority": "normal",
            "confidence": 0.8,
            "source_excerpt": None,
            "source_page": None,
        })

        cursor = StatefulCursor(database)

        result = persist_document_analysis(
            cursor=cursor,
            document_id=DOCUMENT_ID,
            user_id=USER_ID,
            extracted_text="Isi laporan proyek.",
            page_count=1,
            extraction_data={"file_type": "pdf"},
            analysis=make_analysis(),
        )

        self.assertEqual(result["tasks_inserted"], 0)
        self.assertEqual(result["tasks_updated"], 1)
        self.assertEqual(len(database.tasks), 1)
        self.assertEqual(database.tasks[0]["status"], "cancelled")


    def test_same_date_different_deadline_text_is_not_duplicate(self):
        database = InMemoryDB()

        first_cursor = StatefulCursor(database)
        first_result = persist_document_analysis(
            cursor=first_cursor,
            document_id=DOCUMENT_ID,
            user_id=USER_ID,
            extracted_text="Isi laporan proyek.",
            page_count=1,
            extraction_data={"file_type": "pdf"},
            analysis=make_analysis(),
        )

        self.assertEqual(first_result["tasks_inserted"], 1)

        changed_analysis = make_analysis()
        changed_analysis["tasks"][0]["deadline_text"] = (
            "Batas akhir: 20/12/2026"
        )

        second_cursor = StatefulCursor(database)
        second_result = persist_document_analysis(
            cursor=second_cursor,
            document_id=DOCUMENT_ID,
            user_id=USER_ID,
            extracted_text="Isi laporan proyek.",
            page_count=1,
            extraction_data={"file_type": "pdf"},
            analysis=changed_analysis,
        )

        self.assertEqual(second_result["tasks_inserted"], 0)
        self.assertEqual(second_result["tasks_updated"], 1)
        self.assertEqual(len(database.tasks), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
