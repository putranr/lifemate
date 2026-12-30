import base64
import re
from io import BytesIO

from PIL import Image
from pypdf import PdfReader


OCR_MODEL = "@cf/meta/llama-3.2-11b-vision-instruct"
MAX_PAGES = 10
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 24 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_TOKENS = 1024

OCR_PROMPT = (
    "You are a literal OCR transcription engine. "
    "Transcribe only text visibly printed in the image. "
    "Copy every visible word exactly. Preserve original language, "
    "spelling, capitalization, punctuation, numbers, and wording. "
    "Do not describe, summarize, interpret, translate, or explain. "
    "Do not add labels, titles, headings, or text not visible in the image. "

    "HEADING TRANSCRIPTION: "
    "Treat each printed heading as one complete visual text unit. "
    "If a section number or numeric prefix is printed immediately "
    "before a heading, transcribe that number together with the heading "
    "on the same line. "
    "For example, if the image shows '4. JADWAL PENGERJAAN', "
    "the transcription must contain exactly '4. JADWAL PENGERJAAN'. "
    "Do not omit a visible heading number or separate it from its heading. "
    "Do not invent a number when none is visibly printed. "

    "PAGE HEADINGS AND CONTINUATION TITLES: "
    "Transcribe every visible heading and title on every page. "
    "Include continuation titles, repeated document titles, "
    "running headers, and page-specific headings. "
    "Never omit a visible heading because it appears repetitive "
    "or because the page continues a previous page. "
    "Treat each page independently when checking for visible text. "

    "STRUCTURE: "
    "Preserve the original reading order, paragraphs, headings, "
    "lists, and tables. "
    "Do not renumber sections or list items. "
    "Do not omit or duplicate any text. "
    "Transcribe all visible text from top to bottom. "
    "If text is unreadable, write [UNREADABLE]. "

    "Return plain text only, without Markdown or commentary."
)


def _normalize_line(value):
    value = re.sub(r"\*\*(.*?)\*\*", r"\1", value)
    value = re.sub(r"(?m)^\s*[*+-]\s+", "", value)
    return re.sub(r"\s+", " ", value).strip().casefold()


def merge_header(full_text, header_text):
    if not header_text or not header_text.strip():
        return full_text, "ignored_empty"

    candidate = header_text.strip()

    if "[unreadable]" in candidate.casefold():
        return full_text, "ignored_unreadable"

    if len(candidate) > 180:
        return full_text, "rejected_too_long"

    lines = [line.strip() for line in candidate.splitlines() if line.strip()]

    if len(lines) > 12:
        return full_text, "rejected_too_many_lines"

    original_lines = full_text.splitlines()
    original_keys = [_normalize_line(line) for line in original_lines]

    matched_positions = []

    for line in lines:
        key = _normalize_line(line)

        position = next(
            (
                i for i, existing in enumerate(original_keys)
                if key and existing == key
            ),
            None
        )
        matched_positions.append(position)

    # Teks baru hanya boleh ditambahkan jika ada anchor.
    if not any(position is not None for position in matched_positions):
        return full_text, "rejected_no_anchor"

    insertions = {}
    missing = []

    for i, line in enumerate(lines):
        if matched_positions[i] is not None:
            continue

        key = _normalize_line(line)

        if not key or key in [_normalize_line(item) for item in missing]:
            continue

        missing.append(line)

        next_position = next(
            (
                matched_positions[j]
                for j in range(i + 1, len(lines))
                if matched_positions[j] is not None
            ),
            None
        )

        if next_position is not None:
            insert_at = next_position
        else:
            previous_position = next(
                (
                    matched_positions[j]
                    for j in range(i - 1, -1, -1)
                    if matched_positions[j] is not None
                ),
                None
            )
            insert_at = (
                previous_position + 1
                if previous_position is not None
                else 0
            )

        insertions.setdefault(insert_at, []).append(line)

    if not missing:
        return full_text, "already_present"

    merged_lines = []

    for index, line in enumerate(original_lines):
        if index in insertions:
            merged_lines.extend(insertions[index])

        merged_lines.append(line)

    if len(original_lines) in insertions:
        merged_lines.extend(insertions[len(original_lines)])

    return "\n".join(merged_lines), "added"


def _validate_image(image_bytes):
    if not isinstance(image_bytes, bytes) or not image_bytes:
        raise ValueError("Gambar halaman kosong atau tidak valid.")

    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Ukuran gambar halaman melebihi batas 8 MB.")

    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Format gambar tidak didukung.")

            width, height = image.size

            if width <= 0 or height <= 0:
                raise ValueError("Dimensi gambar tidak valid.")

            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError("Resolusi gambar melebihi batas.")

            image.verify()

    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Gambar halaman tidak dapat dibaca.") from exc


def _crop_header(image_bytes, percentage):
    with Image.open(BytesIO(image_bytes)) as image:
        width, height = image.size
        crop_height = max(1, int(height * percentage))

        cropped = image.crop((0, 0, width, crop_height)).convert("RGB")

        output = BytesIO()
        cropped.save(output, format="PNG")

        return output.getvalue()


async def _run_ocr(ai, image_bytes):
    image_base64 = base64.b64encode(image_bytes).decode("ascii")

    payload = {
        "image": image_base64,
        "prompt": OCR_PROMPT,
        "max_tokens": MAX_TOKENS,
        "temperature": 0.0,
        "top_p": 1.0,
        "seed": 42
    }

    # Workers Python menggunakan JavaScript object untuk Workers AI.
    try:
        from js import Object
        from pyodide.ffi import to_js

        ai_input = to_js(
            payload,
            dict_converter=Object.fromEntries
        )
    except ImportError:
        # Memungkinkan pengujian lokal menggunakan mock AI.
        ai_input = payload

    result = await ai.run(OCR_MODEL, ai_input)

    if not hasattr(result, "get"):
        raise RuntimeError("Respons OCR tidak valid.")

    text = result.get("response")

    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("OCR tidak menghasilkan teks.")

    return text.strip()


async def extract_pdf_with_ocr(file_content, ai):
    if not isinstance(file_content, bytes) or not file_content:
        raise ValueError("Konten PDF kosong atau tidak valid.")

    reader = PdfReader(BytesIO(file_content))
    page_count = len(reader.pages)

    if page_count < 1:
        raise ValueError("PDF tidak memiliki halaman.")

    if page_count > MAX_PAGES:
        raise ValueError(
            f"PDF memiliki {page_count} halaman. "
            f"Batas saat ini {MAX_PAGES} halaman."
        )

    blocks = []
    total_image_bytes = 0
    ocr_pages = []
    digital_pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        print(f"[PDF_DIAG] page_extract_start page={page_number}/{page_count}")
        page_text = (page.extract_text() or "").strip()
        print(
            f"[PDF_DIAG] page_extract_done "
            f"page={page_number}/{page_count} chars={len(page_text)}"
        )

        if page_text:
            blocks.append({
                "type": "page",
                "page": page_number,
                "source_index": page_number,
                "method": "text_extraction",
                "text": page_text
            })
            digital_pages.append(page_number)
            continue

        displayed_images = [
            image for image in page.images
            if getattr(image, "is_displayed", True)
        ]

        if not displayed_images:
            blocks.append({
                "type": "page",
                "page": page_number,
                "source_index": page_number,
                "method": "empty",
                "text": ""
            })
            continue

        if len(displayed_images) != 1:
            raise ValueError(
                f"Halaman {page_number} memiliki "
                f"{len(displayed_images)} gambar. "
                "Layout multi-gambar belum didukung OCR."
            )

        image_bytes = bytes(displayed_images[0].data)
        _validate_image(image_bytes)

        total_image_bytes += len(image_bytes)

        if total_image_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise ValueError(
                "Total ukuran gambar PDF melebihi batas 24 MB."
            )

        # Pass 1: OCR seluruh gambar halaman.
        page_text = await _run_ocr(ai, image_bytes)

        # Pass 2: OCR header 10%, kemudian 15%.
        header_statuses = []

        for percentage in (0.10, 0.15):
            header_image = _crop_header(image_bytes, percentage)
            candidate = await _run_ocr(ai, header_image)

            page_text, status = merge_header(page_text, candidate)
            header_statuses.append({
                "crop_percentage": int(percentage * 100),
                "status": status
            })

        blocks.append({
            "type": "page",
            "page": page_number,
            "source_index": page_number,
            "method": "ocr",
            "text": page_text,
            "header_ocr": header_statuses
        })

        ocr_pages.append(page_number)

    extracted_text = "\n\n".join(
        block["text"]
        for block in blocks
        if block["text"].strip()
    )

    return {
        "file_type": "pdf",
        "extraction_status": (
            "success" if extracted_text else "empty"
        ),
        "text": extracted_text,
        "blocks": blocks,
        "page_count": page_count,
        "digital_pages": digital_pages,
        "ocr_pages": ocr_pages,
        "metadata": {}
    }

