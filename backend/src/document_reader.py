import csv
from io import BytesIO, StringIO
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


def read_pdf(file_content: bytes) -> dict:
    reader = PdfReader(BytesIO(file_content))
    blocks = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""

        blocks.append({
            "type": "page",
            "text": text,
            "page": page_number,
            "source_index": page_number,
        })

    full_text = "\n\n".join(
        block["text"] for block in blocks if block["text"].strip()
    )

    if full_text.strip():
        extraction_status = "success"
    else:
        has_images = any(
            len(page.images) > 0
            for page in reader.pages
        )

        extraction_status = "needs_ocr" if has_images else "empty"

    return {
        "file_type": "pdf",
        "extraction_status": extraction_status,
        "text": full_text,
        "blocks": blocks,
        "page_count": len(reader.pages),
        "metadata": {},
    }


def iter_docx_blocks(document):
    for element in document.element.body.iterchildren():
        if element.tag.endswith("}p"):
            yield Paragraph(element, document)

        elif element.tag.endswith("}tbl"):
            yield Table(element, document)


def read_docx(file_content: bytes) -> dict:
    document = Document(BytesIO(file_content))
    blocks = []
    source_index = 0
    table_index = 0

    for item in iter_docx_blocks(document):
        if isinstance(item, Paragraph):
            text = item.text.strip()

            if text:
                source_index += 1
                blocks.append({
                    "type": "paragraph",
                    "text": text,
                    "page": None,
                    "source_index": source_index,
                })

        elif isinstance(item, Table):
            table_index += 1

            for row_index, row in enumerate(item.rows, start=1):
                cells = [cell.text.strip() for cell in row.cells]
                row_text = " | ".join(cells)

                if row_text.strip():
                    source_index += 1
                    blocks.append({
                        "type": "table_row",
                        "text": row_text,
                        "page": None,
                        "source_index": source_index,
                        "table_index": table_index,
                        "row_index": row_index,
                    })

    full_text = "\n\n".join(block["text"] for block in blocks)

    return {
        "file_type": "docx",
        "extraction_status": "success" if full_text.strip() else "empty",
        "text": full_text,
        "blocks": blocks,
        "page_count": None,
        "metadata": {},
    }


def read_txt(file_content: bytes) -> dict:
    text = file_content.decode("utf-8-sig")

    blocks = []
    source_index = 0

    for paragraph in text.splitlines():
        paragraph = paragraph.strip()

        if paragraph:
            source_index += 1
            blocks.append({
                "type": "paragraph",
                "text": paragraph,
                "page": None,
                "source_index": source_index,
            })

    full_text = "\n\n".join(block["text"] for block in blocks)

    return {
        "file_type": "txt",
        "extraction_status": "success" if full_text.strip() else "empty",
        "text": full_text,
        "blocks": blocks,
        "page_count": None,
        "metadata": {},
    }


def read_csv(file_content: bytes) -> dict:
    if b"\\x00" in file_content:
        raise ValueError("File CSV mengandung data biner.")

    text = file_content.decode("utf-8-sig")
    stream = StringIO(text, newline="")
    blocks = []
    source_index = 0

    for row_index, row in enumerate(csv.reader(stream), start=1):
        if row_index > 20000:
            raise ValueError("CSV melebihi batas 20.000 baris.")

        cells = [str(cell).strip() for cell in row]
        row_text = " | ".join(cells)

        if row_text.strip():
            source_index += 1
            blocks.append({
                "type": "table_row",
                "text": row_text,
                "page": None,
                "source_index": source_index,
                "row_index": row_index,
            })

    full_text = "\\n\\n".join(
        block["text"] for block in blocks
    )

    return {
        "file_type": "csv",
        "extraction_status": "success" if full_text.strip() else "empty",
        "text": full_text,
        "blocks": blocks,
        "page_count": None,
        "metadata": {},
    }



def read_document(filename: str, file_content: bytes) -> dict:
    extension = Path(filename).suffix.lower()

    if extension == ".pdf":
        result = read_pdf(file_content)

    elif extension == ".docx":
        result = read_docx(file_content)

    elif extension == ".txt":
        result = read_txt(file_content)

    elif extension == ".csv":
        result = read_csv(file_content)

    else:
        raise ValueError(f"Format dokumen tidak didukung: {extension}")

    result["metadata"]["filename"] = filename

    return result
