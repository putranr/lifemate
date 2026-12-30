import asyncio
import json
import sys
import unittest
import uuid

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).parent / "src"))

# Stub runtime Cloudflare Workers untuk pengujian CPython lokal.
import types

js_stub = types.ModuleType("js")

class ObjectStub:
    @staticmethod
    def fromEntries(items):
        return dict(items)

js_stub.Object = ObjectStub
js_stub.Uint8Array = object()
js_stub.crypto = object()
js_stub.fetch = object()
sys.modules["js"] = js_stub

pyodide_stub = types.ModuleType("pyodide")
pyodide_stub.__path__ = []

ffi_stub = types.ModuleType("pyodide.ffi")
ffi_stub.to_js = lambda value, **kwargs: value

sys.modules["pyodide"] = pyodide_stub
sys.modules["pyodide.ffi"] = ffi_stub

import documents_api


DOCUMENT_ID = uuid.uuid4()
TEST_USER = {"sub": str(uuid.uuid4())}
DOCUMENT_TEXT = (
    "Tugas Pemrograman Web\n"
    "Kumpulkan laporan proyek paling lambat "
    "20 Desember 2026."
)


class MockAI:
    def __init__(
        self,
        should_fail=False,
        classifier_should_fail=False,
    ):
        self.should_fail = should_fail
        self.classifier_should_fail = classifier_should_fail
        self.calls = []

    async def run(self, model, payload):
        self.calls.append((model, payload))

        if self.should_fail:
            raise RuntimeError("Mock AI unavailable")

        messages = (
            payload.get("messages", [])
            if isinstance(payload, dict)
            else []
        )
        prompt = "\n".join(
            str(message.get("content", ""))
            for message in messages
            if isinstance(message, dict)
        )

        if "Klasifikasikan dokumen akademik berikut" in prompt:
            if self.classifier_should_fail:
                raise RuntimeError("Mock classifier unavailable")

            classification = {
                "category_code": "C1",
                "confidence": 0.95,
                "rationale": (
                    "Dokumen berisi instruksi pengerjaan tugas "
                    "dan ketentuan pengumpulan."
                ),
                "evidence": ["Tugas Pemrograman Web"],
            }
            return {
                "response": json.dumps(
                    classification,
                    ensure_ascii=False,
                )
            }

        result = {
            "document_title": "Tugas Pemrograman Web",
            "document_type": "academic",
            "summary": "Dokumen berisi tugas laporan proyek.",
            "main_topics": ["Pemrograman Web"],
            "subject_or_context": "Akademik",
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
                "source_page": None,
            }],
            "important_information": [],
        }

        return {
            "response": json.dumps(result, ensure_ascii=False)
        }


class MockR2Object:
    async def arrayBuffer(self):
        return DOCUMENT_TEXT.encode("utf-8")


class MockBucket:
    def __init__(self):
        self.get_calls = []

    async def get(self, storage_key):
        self.get_calls.append(storage_key)
        return MockR2Object()


class MockCursor:
    def __init__(self, statements, claim_conflict=False):
        self.statements = statements
        self.claim_conflict = claim_conflict
        self.rowcount = 1

    def execute(self, query, params=None):
        self.statements.append((query, params))

        if "SET processing_status = 'processing'" in query:
            self.rowcount = 0 if self.claim_conflict else 1
        elif "SELECT" in query and "document_tasks" in query:
            self.rowcount = 0
        else:
            self.rowcount = 1

    def fetchall(self):
        return []

    def close(self):
        pass


class MockConnection:
    def __init__(self, statements):
        self.statements = statements
        self._cursor = MockCursor(statements)
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


def make_row():
    return (
        str(DOCUMENT_ID),
        "tugas.txt",
        "text/plain",
        len(DOCUMENT_TEXT),
        "a" * 64,
        "study",
        "uploaded",
        None,
        None,
        None,
        None,
        None,
        None,
        {},
        None,
        "documents/test/tugas.txt",
    )


class DocumentProcessIntegrationTests(unittest.TestCase):

    def run_endpoint(
        self,
        should_fail=False,
        claim_conflict=False,
        classifier_should_fail=False,
    ):
        ai = MockAI(
            should_fail=should_fail,
            classifier_should_fail=classifier_should_fail,
        )
        bucket = MockBucket()
        statements = []
        connections = []

        def make_connection(env):
            connection = MockConnection(statements)
            connection._cursor.claim_conflict = claim_conflict
            connections.append(connection)
            return connection

        env = SimpleNamespace(
            AI=ai,
            DOCUMENTS_BUCKET=bucket,
        )

        request = SimpleNamespace(
            scope={"env": env},
            headers={},
        )

        self.last_statements = statements
        self.last_connections = connections
        self.last_ai = ai
        self.last_bucket = bucket

        with (
            patch.object(
                documents_api,
                "get_document_row",
                new=AsyncMock(return_value=make_row()),
            ),
            patch.object(
                documents_api,
                "get_documents_bucket",
                return_value=bucket,
            ),
            patch.object(
                documents_api,
                "connect_memory_database",
                side_effect=make_connection,
            ),
        ):
            result = asyncio.run(
                documents_api.process_document(
                    DOCUMENT_ID,
                    request,
                    TEST_USER,
                )
            )

        self.last_statements = statements
        self.last_connections = connections

        return result, ai, statements, connections

    def test_successful_document_processing(self):
        result, ai, statements, connections = self.run_endpoint()

        self.assertTrue(result["success"])
        self.assertEqual(result["processing_status"], "ready")
        self.assertEqual(result["tasks_detected"], 1)
        self.assertEqual(result["tasks_inserted"], 1)
        self.assertEqual(result["tasks_updated"], 0)
        expected_extracted_text = "\n\n".join(
            line.strip()
            for line in DOCUMENT_TEXT.splitlines()
            if line.strip()
        )
        self.assertEqual(
            result["text_length"],
            len(expected_extracted_text),
        )
        self.assertEqual(len(ai.calls), 2)
        self.assertEqual(
            result["academic_classification"]["category_code"],
            "C1",
        )
        self.assertEqual(
            result["academic_classification"]["status"],
            "classified",
        )

        queries = "\n".join(query for query, _ in statements)

        self.assertIn("extracted_text = %s", queries)
        self.assertIn("INSERT INTO public.document_tasks", queries)
        self.assertIn("summary = %s", queries)
        self.assertTrue(all(c.committed for c in connections))

    def test_classifier_failure_does_not_block_document_intelligence(self):
        result, ai, statements, connections = self.run_endpoint(
            classifier_should_fail=True,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["processing_status"], "ready")
        self.assertEqual(result["tasks_detected"], 1)
        self.assertEqual(
            result["academic_classification"]["status"],
            "failed",
        )
        self.assertIsNone(
            result["academic_classification"]["category_code"],
        )
        self.assertEqual(len(ai.calls), 2)
        self.assertTrue(all(c.committed for c in connections))

    def test_ai_failure_preserves_extracted_text(self):
        with self.assertRaises(HTTPException) as context:
            self.run_endpoint(should_fail=True)

        self.assertEqual(context.exception.status_code, 422)

        statements = self.last_statements
        connections = self.last_connections

        queries = [query for query, _ in statements]

        # Teks hasil ekstraksi harus tersimpan sebelum AI dipanggil.
        extraction_update = next(
            params for query, params in statements
            if "SET extracted_text = %s" in query
        )

        expected_text = "\n\n".join(
            line.strip()
            for line in DOCUMENT_TEXT.splitlines()
            if line.strip()
        )

        self.assertEqual(extraction_update[0], expected_text)

        # Kegagalan AI harus mengubah status dokumen menjadi failed.
        self.assertTrue(any(
            "SET processing_status = 'failed'" in query
            for query in queries
        ))

        # Semua transaksi harus berhasil commit.
        self.assertTrue(all(c.committed for c in connections))


    def test_concurrent_processing_claim_returns_conflict(self):
        with self.assertRaises(HTTPException) as context:
            self.run_endpoint(claim_conflict=True)

        self.assertEqual(context.exception.status_code, 409)

        # Request yang kalah tidak boleh membaca R2 atau memanggil AI.
        self.assertEqual(self.last_bucket.get_calls, [])
        self.assertEqual(self.last_ai.calls, [])

        claim_queries = [
            query for query, _ in self.last_statements
            if "SET processing_status = 'processing'" in query
        ]

        self.assertEqual(len(claim_queries), 1)
        self.assertIn(
            "AND processing_status <> 'processing'",
            claim_queries[0],
        )

        self.assertTrue(self.last_connections[0].rolled_back)


if __name__ == "__main__":
    unittest.main(verbosity=2)
