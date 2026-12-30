from io import BytesIO
from docx import Document

from src.document_reader import read_document

doc = Document()
doc.add_paragraph("PARAGRAF PERTAMA")

table1 = doc.add_table(rows=1, cols=2)
table1.rows[0].cells[0].text = "TABEL PERTAMA"
table1.rows[0].cells[1].text = "DATA 1"

doc.add_paragraph("PARAGRAF KEDUA")

table2 = doc.add_table(rows=1, cols=1)
table2.rows[0].cells[0].text = "TABEL KEDUA"

doc.add_paragraph("PARAGRAF KETIGA")

buffer = BytesIO()
doc.save(buffer)

result = read_document("order_test.docx", buffer.getvalue())

for block in result["blocks"]:
    print(block["source_index"], block["type"], block["text"])

expected = [
    "PARAGRAF PERTAMA",
    "TABEL PERTAMA | DATA 1",
    "PARAGRAF KEDUA",
    "TABEL KEDUA",
    "PARAGRAF KETIGA",
]

actual = [block["text"] for block in result["blocks"]]

assert actual == expected, f"Urutan salah!\nExpected: {expected}\nActual: {actual}"

print("\nDOCX ORDER TEST PASSED")
