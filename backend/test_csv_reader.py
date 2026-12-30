import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from document_reader import read_document


class CsvReaderTests(unittest.TestCase):

    def test_csv_with_header_and_quoted_comma(self):
        content = (
            b"Nama Tugas,Deskripsi,Deadline\n"
            b"Pemrograman Web,\"Buat API, lalu dokumentasikan\",20-12-2026\n"
        )

        result = read_document("tugas.csv", content)

        self.assertEqual(result["file_type"], "csv")
        self.assertEqual(result["extraction_status"], "success")
        self.assertIn("Buat API, lalu dokumentasikan", result["text"])
        self.assertEqual(len(result["blocks"]), 2)

    def test_csv_utf8_bom(self):
        content = "\ufeffNama,Nilai\nBudi,90\n".encode("utf-8")
        result = read_document("nilai.csv", content)

        self.assertIn("Budi | 90", result["text"])

    def test_empty_csv(self):
        result = read_document("kosong.csv", b"")

        self.assertEqual(result["extraction_status"], "empty")
        self.assertEqual(result["text"], "")

    def test_csv_metadata(self):
        result = read_document("data.csv", b"Nama,Nilai\nBudi,90\n")

        self.assertEqual(result["metadata"]["filename"], "data.csv")


if __name__ == "__main__":
    unittest.main(verbosity=2)
