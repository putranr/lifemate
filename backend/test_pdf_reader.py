from io import BytesIO

from pypdf import PdfReader
from src.document_reader import read_document

# Membuat PDF sederhana dengan objek PDF dan content stream teks
objects = [
    b"<< /Type /Catalog /Pages 2 0 R >>",
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    b"<< /Length 76 >>\nstream\nBT /F1 12 Tf 100 750 Td (LifeMate PDF Reader Test) Tj 0 -25 Td (Deadline: 30 November 2026) Tj ET\nendstream",
]

pdf = bytearray(b"%PDF-1.4\n")
offsets = [0]

for i, obj in enumerate(objects, start=1):
    offsets.append(len(pdf))
    pdf.extend(f"{i} 0 obj\n".encode())
    pdf.extend(obj)
    pdf.extend(b"\nendobj\n")

xref_offset = len(pdf)
pdf.extend(f"xref\n0 {len(objects)+1}\n".encode())
pdf.extend(b"0000000000 65535 f \n")

for offset in offsets[1:]:
    pdf.extend(f"{offset:010d} 00000 n \n".encode())

pdf.extend(
    f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
)

result = read_document("test.pdf", bytes(pdf))

print("File type:", result["file_type"])
print("Status:", result["extraction_status"])
print("Page count:", result["page_count"])
print("Extracted text:")
print(result["text"])

assert result["extraction_status"] == "success"
assert "LifeMate PDF Reader Test" in result["text"]
assert "Deadline: 30 November 2026" in result["text"]

print("\nPDF TEXT EXTRACTION TEST PASSED")
