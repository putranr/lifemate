from pathlib import Path
from pypdf import PdfReader

def extract_pdf_text(pdf_path):
    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")

    reader = PdfReader(str(path))
    page_texts = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        page_texts.append(text)
        print(f"Halaman {page_number}: {len(text)} karakter")

    extracted_text = "\n\n".join(page_texts).strip()

    print("\n--- HASIL EKSTRAKSI ---")
    print("Jumlah halaman:", len(reader.pages))
    print("Total karakter:", len(extracted_text))

    if not extracted_text:
        print("Tidak ada teks yang berhasil diekstrak.")
    else:
        print("\nPreview teks:")
        print(extracted_text[:2000])

    return extracted_text

if __name__ == "__main__":
    pdf_path = input("Masukkan path PDF: ").strip().strip('"')
    extract_pdf_text(pdf_path)
