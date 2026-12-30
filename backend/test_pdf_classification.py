from io import BytesIO

from pypdf import PdfWriter

from src.document_reader import read_document

# Tes PDF scan berbasis gambar
scan_result = read_document(
    "scan_test.pdf",
    open("scan_test.pdf", "rb").read()
)

print("===== IMAGE PDF =====")
print("Status:", scan_result["extraction_status"])
print("Page count:", scan_result["page_count"])

# Tes PDF kosong
writer = PdfWriter()
writer.add_blank_page(width=595, height=842)

buffer = BytesIO()
writer.write(buffer)

blank_result = read_document("blank_test.pdf", buffer.getvalue())

print("\n===== BLANK PDF =====")
print("Status:", blank_result["extraction_status"])
print("Page count:", blank_result["page_count"])

print("\nTEST SCRIPT CREATED")
