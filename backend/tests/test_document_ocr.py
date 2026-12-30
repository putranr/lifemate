import asyncio
import sys
import unittest

from base64 import b64decode
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import document_ocr as ocr


def make_jpeg(width=100, height=100, color=(30, 90, 160)):
    output = BytesIO()
    Image.new("RGB", (width, height), color).save(
        output, format="JPEG"
    )
    return output.getvalue()


def make_pdf(pages):
    """
    Generate a small PDF without external PDF-generation libraries.

    Each page:
      {
          "text": optional digital text,
          "images": optional list of JPEG byte strings
      }
    """
    objects = {}

    page_count = len(pages)
    page_ids = list(range(3, 3 + page_count))
    content_ids = list(range(3 + page_count, 3 + 2 * page_count))

    next_image_id = 3 + 2 * page_count
    page_image_ids = []
    all_images = []

    for page in pages:
        current_ids = []

        for image_bytes in page.get("images", []):
            current_ids.append(next_image_id)
            all_images.append((next_image_id, image_bytes))
            next_image_id += 1

        page_image_ids.append(current_ids)

    font_id = next_image_id

    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    kids = b" ".join(
        f"{page_id} 0 R".encode()
        for page_id in page_ids
    )

    objects[2] = (
        b"<< /Type /Pages /Kids ["
        + kids
        + b"] /Count "
        + str(page_count).encode()
        + b" >>"
    )

    for index, page in enumerate(pages):
        text = page.get("text")
        image_ids = page_image_ids[index]

        resources = [b"/ProcSet [/PDF /Text /ImageC]"]

        if text is not None:
            resources.append(
                b"/Font << /F1 "
                + str(font_id).encode()
                + b" 0 R >>"
            )

        if image_ids:
            entries = []

            for image_index, image_id in enumerate(image_ids):
                entries.append(
                    b"/Im"
                    + str(image_index).encode()
                    + b" "
                    + str(image_id).encode()
                    + b" 0 R"
                )

            resources.append(
                b"/XObject << "
                + b" ".join(entries)
                + b" >>"
            )

        page_resources = (
            b"<< " + b" ".join(resources) + b" >>"
        )

        content = bytearray()

        if text is not None:
            safe_text = text.replace("\\", "\\\\")
            safe_text = safe_text.replace("(", "\\(")
            safe_text = safe_text.replace(")", "\\)")

            content.extend(
                b"BT /F1 12 Tf 72 720 Td ("
                + safe_text.encode("utf-8")
                + b") Tj ET\n"
            )

        for image_index in range(len(image_ids)):
            content.extend(
                (
                    f"q\n100 0 0 100 {image_index * 120} 0 cm\n"
                    f"/Im{image_index} Do\nQ\n"
                ).encode()
            )

        content_bytes = bytes(content)

        page_id = page_ids[index]
        content_id = content_ids[index]

        objects[page_id] = (
            b"<< /Type /Page /Parent 2 0 R "
            b"/MediaBox [0 0 595 842] "
            b"/Resources "
            + page_resources
            + b" /Contents "
            + str(content_id).encode()
            + b" 0 R >>"
        )

        objects[content_id] = (
            b"<< /Length "
            + str(len(content_bytes)).encode()
            + b" >>\nstream\n"
            + content_bytes
            + b"\nendstream"
        )

    objects[font_id] = (
        b"<< /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica >>"
    )

    for image_id, image_bytes in all_images:
        objects[image_id] = (
            b"<< /Type /XObject /Subtype /Image "
            b"/Width 100 /Height 100 "
            b"/ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 "
            b"/Filter /DCTDecode "
            b"/Length "
            + str(len(image_bytes)).encode()
            + b" >>\nstream\n"
            + image_bytes
            + b"\nendstream"
        )

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]

    for object_id in range(1, len(objects) + 1):
        offsets.append(len(pdf))
        pdf.extend(f"{object_id} 0 obj\n".encode())
        pdf.extend(objects[object_id])
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)

    pdf.extend(
        f"xref\n0 {len(objects) + 1}\n".encode()
    )
    pdf.extend(b"0000000000 65535 f \n")

    for offset in offsets[1:]:
        pdf.extend(
            f"{offset:010d} 00000 n \n".encode()
        )

    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode()
    )

    return bytes(pdf)


class FakeAI:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    async def run(self, model, payload):
        self.calls.append((model, payload))

        if not self.responses:
            return {"response": "OCR TEST RESULT"}

        response = self.responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return response


class FakeImage:
    def __init__(self, image_format="JPEG", size=(100, 100)):
        self.format = image_format
        self.size = size
        self.verified = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def verify(self):
        self.verified = True


class MergeHeaderTests(unittest.TestCase):

    def test_empty_header_is_ignored(self):
        result, status = ocr.merge_header("Existing text", "  ")
        self.assertEqual(result, "Existing text")
        self.assertEqual(status, "ignored_empty")

    def test_unreadable_header_is_ignored(self):
        result, status = ocr.merge_header(
            "Existing text", "[UNREADABLE]"
        )
        self.assertEqual(result, "Existing text")
        self.assertEqual(status, "ignored_unreadable")

    def test_header_longer_than_180_characters_is_rejected(self):
        result, status = ocr.merge_header(
            "Existing text", "X" * 181
        )
        self.assertEqual(result, "Existing text")
        self.assertEqual(status, "rejected_too_long")

    def test_more_than_12_header_lines_is_rejected(self):
        candidate = "\n".join(["x"] * 13)
        result, status = ocr.merge_header(
            "Existing text", candidate
        )
        self.assertEqual(result, "Existing text")
        self.assertEqual(status, "rejected_too_many_lines")

    def test_header_without_anchor_is_rejected(self):
        result, status = ocr.merge_header(
            "Existing body", "Unrelated new heading"
        )
        self.assertEqual(result, "Existing body")
        self.assertEqual(status, "rejected_no_anchor")

    def test_existing_header_is_not_duplicated(self):
        result, status = ocr.merge_header(
            "TITLE\nBody", "TITLE"
        )
        self.assertEqual(result, "TITLE\nBody")
        self.assertEqual(status, "already_present")

    def test_missing_heading_is_inserted_before_anchor(self):
        result, status = ocr.merge_header(
            "Existing heading\nBody",
            "New heading\nExisting heading"
        )
        self.assertEqual(status, "added")
        self.assertTrue(
            result.startswith("New heading\nExisting heading")
        )

    def test_duplicate_missing_heading_is_added_only_once(self):
        result, status = ocr.merge_header(
            "Anchor",
            "New heading\nNew heading\nAnchor"
        )
        self.assertEqual(status, "added")
        self.assertEqual(result.count("New heading"), 1)


class ImageValidationTests(unittest.TestCase):

    def test_valid_jpeg_is_accepted(self):
        image_bytes = make_jpeg()
        ocr._validate_image(image_bytes)

    def test_empty_image_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "kosong"):
            ocr._validate_image(b"")

    def test_non_bytes_image_is_rejected(self):
        with self.assertRaises(ValueError):
            ocr._validate_image("not bytes")

    def test_image_over_8mb_is_rejected_before_decode(self):
        oversized = b"x" * (ocr.MAX_IMAGE_BYTES + 1)

        with self.assertRaisesRegex(ValueError, "8 MB"):
            ocr._validate_image(oversized)

    def test_unsupported_image_format_is_rejected(self):
        fake = FakeImage(image_format="BMP")

        with patch.object(ocr.Image, "open", return_value=fake):
            with self.assertRaisesRegex(ValueError, "Format gambar"):
                ocr._validate_image(b"fake-image")

    def test_invalid_image_bytes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "tidak dapat dibaca"):
            ocr._validate_image(b"not a real image")

    def test_image_over_40m_pixels_is_rejected(self):
        fake = FakeImage(size=(7000, 6000))

        with patch.object(ocr.Image, "open", return_value=fake):
            with self.assertRaisesRegex(ValueError, "Resolusi"):
                ocr._validate_image(b"fake-image")

    def test_exact_40m_pixel_boundary_is_accepted(self):
        fake = FakeImage(size=(8000, 5000))

        with patch.object(ocr.Image, "open", return_value=fake):
            ocr._validate_image(b"fake-image")

        self.assertTrue(fake.verified)

    def test_header_crop_returns_valid_png(self):
        source = make_jpeg(200, 100)
        cropped = ocr._crop_header(source, 0.10)

        with Image.open(BytesIO(cropped)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (200, 10))


class RunOcrTests(unittest.TestCase):

    def test_ocr_payload_and_response(self):
        ai = FakeAI([{"response": " TRANSCRIBED TEXT "}])
        image_bytes = make_jpeg()

        with patch.dict(
            sys.modules,
            {"js": None, "pyodide": None, "pyodide.ffi": None}
        ):
            result = asyncio.run(
                ocr._run_ocr(ai, image_bytes)
            )

        self.assertEqual(result, "TRANSCRIBED TEXT")
        self.assertEqual(len(ai.calls), 1)

        model, payload = ai.calls[0]

        self.assertEqual(model, ocr.OCR_MODEL)
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertEqual(payload["temperature"], 0.0)
        self.assertEqual(
            b64decode(payload["image"]),
            image_bytes
        )
        self.assertIn("literal OCR transcription engine", payload["prompt"])

    def test_empty_ocr_response_is_rejected(self):
        ai = FakeAI([{"response": "  "}])

        with patch.dict(
            sys.modules,
            {"js": None, "pyodide": None, "pyodide.ffi": None}
        ):
            with self.assertRaisesRegex(RuntimeError, "tidak menghasilkan teks"):
                asyncio.run(
                    ocr._run_ocr(ai, make_jpeg())
                )

    def test_invalid_ai_result_is_rejected(self):
        ai = FakeAI([None])

        with patch.dict(
            sys.modules,
            {"js": None, "pyodide": None, "pyodide.ffi": None}
        ):
            with self.assertRaisesRegex(RuntimeError, "Respons OCR tidak valid"):
                asyncio.run(
                    ocr._run_ocr(ai, make_jpeg())
                )


class PdfExtractionTests(unittest.TestCase):

    def test_digital_pdf_uses_text_extraction_without_ocr(self):
        pdf = make_pdf([
            {"text": "DIGITAL_PDF_MARKER", "images": []}
        ])

        ai = FakeAI()

        result = asyncio.run(
            ocr.extract_pdf_with_ocr(pdf, ai)
        )

        self.assertEqual(result["file_type"], "pdf")
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["digital_pages"], [1])
        self.assertEqual(result["ocr_pages"], [])
        self.assertIn("DIGITAL_PDF_MARKER", result["text"])
        self.assertEqual(result["blocks"][0]["method"], "text_extraction")
        self.assertEqual(len(ai.calls), 0)

    def test_scanned_pdf_runs_full_ocr_and_two_header_passes(self):
        jpeg = make_jpeg()

        pdf = make_pdf([
            {"text": None, "images": [jpeg]}
        ])

        ai = FakeAI([
            {"response": "SCAN_MARKER\nTask One"},
            {"response": "SCAN_MARKER"},
            {"response": "SCAN_MARKER"},
        ])

        with patch.dict(
            sys.modules,
            {"js": None, "pyodide": None, "pyodide.ffi": None}
        ):
            result = asyncio.run(
                ocr.extract_pdf_with_ocr(pdf, ai)
            )

        self.assertEqual(result["digital_pages"], [])
        self.assertEqual(result["ocr_pages"], [1])
        self.assertEqual(result["extraction_status"], "success")
        self.assertIn("SCAN_MARKER", result["text"])
        self.assertIn("Task One", result["text"])
        self.assertEqual(len(ai.calls), 3)
        self.assertEqual(
            [item["crop_percentage"] for item in
             result["blocks"][0]["header_ocr"]],
            [10, 15]
        )

    def test_empty_page_returns_empty_extraction(self):
        pdf = make_pdf([
            {"text": None, "images": []}
        ])

        ai = FakeAI()
        result = asyncio.run(
            ocr.extract_pdf_with_ocr(pdf, ai)
        )

        self.assertEqual(result["extraction_status"], "empty")
        self.assertEqual(result["text"], "")
        self.assertEqual(result["blocks"][0]["method"], "empty")
        self.assertEqual(len(ai.calls), 0)

    def test_exactly_10_pages_are_allowed(self):
        pdf = make_pdf([
            {"text": None, "images": []}
            for _ in range(10)
        ])

        result = asyncio.run(
            ocr.extract_pdf_with_ocr(pdf, FakeAI())
        )

        self.assertEqual(result["page_count"], 10)
        self.assertEqual(result["extraction_status"], "empty")

    def test_11_pages_are_rejected(self):
        pdf = make_pdf([
            {"text": None, "images": []}
            for _ in range(11)
        ])

        with self.assertRaisesRegex(ValueError, "Batas saat ini 10"):
            asyncio.run(
                ocr.extract_pdf_with_ocr(pdf, FakeAI())
            )

    def test_multiple_images_on_one_page_are_rejected(self):
        jpeg = make_jpeg()

        pdf = make_pdf([
            {"text": None, "images": [jpeg, jpeg]}
        ])

        with self.assertRaisesRegex(ValueError, "2 gambar"):
            asyncio.run(
                ocr.extract_pdf_with_ocr(pdf, FakeAI())
            )

    def test_invalid_embedded_image_is_rejected(self):
        pdf = make_pdf([
            {"text": None, "images": [b"NOT_A_REAL_JPEG"]}
        ])

        with self.assertRaises(Exception):
            asyncio.run(
                ocr.extract_pdf_with_ocr(pdf, FakeAI())
            )

    def test_total_image_size_limit_is_enforced(self):
        jpeg = make_jpeg()

        pdf = make_pdf([
            {"text": None, "images": [jpeg]},
            {"text": None, "images": [jpeg]},
        ])

        ai = FakeAI([
            {"response": "PAGE ONE"},
            {"response": "PAGE ONE"},
            {"response": "PAGE ONE"},
        ])

        with patch.object(
            ocr,
            "MAX_TOTAL_IMAGE_BYTES",
            len(jpeg)
        ):
            with patch.dict(
                sys.modules,
                {"js": None, "pyodide": None, "pyodide.ffi": None}
            ):
                with self.assertRaisesRegex(ValueError, "24 MB"):
                    asyncio.run(
                        ocr.extract_pdf_with_ocr(pdf, ai)
                    )

        self.assertEqual(len(ai.calls), 3)

    def test_malformed_pdf_is_rejected(self):
        malformed = (
            b"%PDF-1.4\n"
            b"This is not a valid PDF.\n"
            b"%%EOF\n"
        )

        with self.assertRaises(Exception):
            asyncio.run(
                ocr.extract_pdf_with_ocr(
                    malformed,
                    FakeAI()
                )
            )

    def test_empty_pdf_bytes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Konten PDF kosong"):
            asyncio.run(
                ocr.extract_pdf_with_ocr(b"", FakeAI())
            )

    def test_non_bytes_pdf_input_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Konten PDF kosong"):
            asyncio.run(
                ocr.extract_pdf_with_ocr("not bytes", FakeAI())
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
