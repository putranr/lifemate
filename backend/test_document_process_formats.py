import asyncio
import json
import sys
import unittest
import uuid

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from docx import Document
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
import document_ocr


DOCUMENT_ID = uuid.uuid4()
TEST_USER = {"sub": str(uuid.uuid4())}

DOCUMENT_TEXT = (
    "Tugas Pemrograman Web\n"
    "Kumpulkan laporan proyek paling lambat "
    "20 Desember 2026."
)

SOURCE_EXCERPT = (
    "Kumpulkan laporan proyek paling lambat "
    "20 Desember 2026."
)

FORMATS = {
    "txt": ("tugas.txt", "text/plain"),
    "docx": (
        "tugas.docx",
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document",
    ),
    "pdf": ("tugas.pdf", "application/pdf"),
}


def make_content(file_type):
    if file_type == "txt":
        return DOCUMENT_TEXT.encode("utf-8")

    if file_type == "docx":
        document = Document()
        document.add_paragraph("Tugas Pemrograman Web")
        document.add_paragraph(SOURCE_EXCERPT)

        buffer = BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    if file_type == "pdf":
        # PDF bytes tidak diparse pada tes ini karena OCR di-mock.
        return b"%PDF-MOCK-DOCUMENT"

    raise ValueError(file_type)


def make_extraction():
    return {
        "file_type": "pdf",
        "extraction_status": "success",
        "text": DOCUMENT_TEXT,
        "blocks": [{
            "type": "page",
            "page": 1,
            "source_index": 1,
            "method": "ocr",
            "text": DOCUMENT_TEXT,
        }],
        "page_count": 1,
        "digital_pages": [],
        "ocr_pages": [1],
        "metadata": {},
    }


class MockAI:
    def __init__(self, source_page=None):
        self.calls = []
        self.source_page = source_page

    async def run(self, model, payload):
        self.calls.append((model, payload))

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
                "source_excerpt": SOURCE_EXCERPT,
                "source_page": self.source_page,
            }],
            "important_information": [],
        }

        return {
            "response": json.dumps(result, ensure_ascii=False)
        }


class MockR2Object:
    def __init__(self, content):
        self.content = content

    async def arrayBuffer(self):
        return self.content


class MockBucket:
    def __init__(self, content):
        self.content = content
        self.requested_keys = []

    async def get(self, storage_key):
        self.requested_keys.append(storage_key)
        return MockR2Object(self.content)


class MockCursor:
    def __init__(self, statements):
        self.statements = statements
        self.rowcount = 1

    def execute(self, query, params=None):
        self.statements.append((query, params))

        if "SELECT" in query and "document_tasks" in query:
            self.rowcount = 0
        else:
            self.rowcount = 1

    def fetchall(self):
        return []

    def close(self):
        pass


class MockConnection:
    def __init__(self, statements):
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


def make_row(file_type, content):
    filename, mime_type = FORMATS[file_type]

    return (
        str(DOCUMENT_ID),
        filename,
        mime_type,
        len(content),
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
        f"documents/test/{filename}",
    )


class DocumentProcessFormatTests(unittest.TestCase):

    def run_format(self, file_type):
        content = make_content(file_type)
        row = make_row(file_type, content)

        ai = MockAI(source_page=1 if file_type == "pdf" else None)
        bucket = MockBucket(content)
        statements = []
        connections = []

        def make_connection(env):
            connection = MockConnection(statements)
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

        ocr_mock = AsyncMock(return_value=make_extraction())

        self.last_statements = statements
        self.last_connections = connections

        with (
            patch.object(
                documents_api,
                "get_document_row",
                new=AsyncMock(return_value=row),
            ),
            patch.object(
                documents_api,
                "connect_memory_database",
                side_effect=make_connection,
            ),
            patch.object(
                document_ocr,
                "extract_pdf_with_ocr",
                new=ocr_mock,
            ),
        ):
            result = asyncio.run(
                documents_api.process_document(
                    DOCUMENT_ID,
                    request,
                    TEST_USER,
                )
            )

        return result, ai, ocr_mock, bucket, statements, connections, content

    def assert_success(
        self,
        result,
        ai,
        statements,
        connections,
    ):
        self.assertTrue(result["success"])
        self.assertEqual(result["processing_status"], "ready")
        self.assertEqual(result["tasks_detected"], 1)
        self.assertEqual(result["tasks_inserted"], 1)
        self.assertEqual(result["tasks_updated"], 0)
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

        self.assertTrue(connections)
        self.assertTrue(all(c.committed for c in connections))

    def test_txt_processing(self):
        result, ai, ocr, bucket, statements, connections, content = (
            self.run_format("txt")
        )

        self.assertEqual(result["file_type"], "txt")
        self.assertEqual(result["page_count"], None)
        self.assertEqual(ocr.await_count, 0)
        self.assertEqual(bucket.requested_keys, [
            "documents/test/tugas.txt"
        ])

        self.assert_success(result, ai, statements, connections)

    def test_docx_processing(self):
        result, ai, ocr, bucket, statements, connections, content = (
            self.run_format("docx")
        )

        self.assertEqual(result["file_type"], "docx")
        self.assertEqual(result["page_count"], None)
        self.assertGreater(len(content), 0)
        self.assertEqual(ocr.await_count, 0)

        self.assert_success(result, ai, statements, connections)

    def test_pdf_ocr_processing(self):
        result, ai, ocr, bucket, statements, connections, content = (
            self.run_format("pdf")
        )

        self.assertEqual(result["file_type"], "pdf")
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["ocr_pages"], [1])
        self.assertEqual(ocr.await_count, 1)

        ocr.assert_awaited_once_with(content, ai)

        self.assert_success(result, ai, statements, connections)


if __name__ == "__main__":
    unittest.main(verbosity=2)
