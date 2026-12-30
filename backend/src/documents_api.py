import hashlib
import re
import uuid
from io import BytesIO

from urllib.parse import quote, unquote

from pypdf import PdfReader
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from auth import get_current_user
from fastapi.responses import Response

from memory_api import (
    connect_memory_database,
    db_lock,
    get_environment,
)


router = APIRouter(prefix="/documents", tags=["documents"])

MAX_FILE_SIZE = 10 * 1024 * 1024

DOCUMENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}

ALLOWED_CATEGORIES = {"study", "work", "personal", "other"}
ALLOWED_STATUSES = {"uploaded", "processing", "ready", "failed"}


def get_documents_bucket(env):
    try:
        return env.DOCUMENTS_BUCKET
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Documents storage belum tersedia.",
        )


def safe_filename(value):
    if not isinstance(value, str):
        raise HTTPException(
            status_code=400,
            detail="Nama file tidak valid.",
        )

    name = unquote(value).replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()

    if not name or name in {".", ".."} or len(name) > 255:
        raise HTTPException(
            status_code=400,
            detail="Nama file tidak valid.",
        )

    return name


def serialize_document(row):
    return {
        "id": row[0],
        "original_filename": row[1],
        "mime_type": row[2],
        "file_size": int(row[3]),
        "sha256": row[4],
        "category": row[5],
        "processing_status": row[6],
        "summary": row[7],
        "created_at": row[8].isoformat() if row[8] else None,
        "updated_at": row[9].isoformat() if row[9] else None,
        "processed_at": row[10].isoformat() if row[10] else None,
        "extraction_error": row[11],
    }


def r2_array_buffer_to_bytes(array_buffer):
    """
    Convert JavaScript ArrayBuffer from R2 into Python bytes.
    Python Workers expose JavaScript buffers through Pyodide proxies.
    """
    if hasattr(array_buffer, "to_py"):
        return bytes(array_buffer.to_py())

    return bytes(array_buffer)


def validate_file_content(filename, mime_type, content):
    extension = "." + filename.rsplit(".", 1)[-1].casefold() \
        if "." in filename else ""

    expected_mime = DOCUMENT_TYPES.get(extension)

    if expected_mime is None or expected_mime != mime_type:
        raise HTTPException(
            status_code=415,
            detail="Format file tidak didukung atau MIME type tidak cocok.",
        )

    if mime_type == "application/pdf":
        if b"%PDF-" not in content[:1024]:
            raise HTTPException(
                status_code=415,
                detail="Isi file bukan PDF yang valid.",
            )

    elif mime_type == DOCUMENT_TYPES[".docx"]:
        if not content.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=415,
                detail="Isi file bukan DOCX yang valid.",
            )

    elif mime_type == "text/plain":
        if b"\x00" in content:
            raise HTTPException(
                status_code=415,
                detail="File TXT mengandung data biner.",
            )

        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=415,
                detail="File TXT harus menggunakan encoding UTF-8.",
            )

    elif mime_type == "text/csv":
        if b"\\x00" in content:
            raise HTTPException(
                status_code=415,
                detail="File CSV mengandung data biner.",
            )

        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=415,
                detail="File CSV harus menggunakan encoding UTF-8.",
            )


async def read_limited_request_body(request):
    content_length = request.headers.get("content-length")

    if content_length:
        try:
            declared_size = int(content_length)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Content-Length tidak valid.",
            )

        if declared_size < 0 or declared_size > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Ukuran file maksimal 10 MB.",
            )

    content = bytearray()

    async for chunk in request.stream():
        if not isinstance(chunk, (bytes, bytearray)):
            raise HTTPException(
                status_code=400,
                detail="Format request body tidak valid.",
            )

        if len(content) + len(chunk) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Ukuran file maksimal 10 MB.",
            )

        content.extend(chunk)

    if not content:
        raise HTTPException(
            status_code=400,
            detail="File kosong.",
        )

    return bytes(content)


async def get_document_row(env, document_id, user_id):
    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                SELECT
                    id::text,
                    original_filename,
                    mime_type,
                    file_size,
                    sha256,
                    category,
                    processing_status,
                    summary,
                    created_at,
                    updated_at,
                    processed_at,
                    extraction_error,
                    extracted_text,
                    extraction_data,
                    page_count,
                    storage_key
                FROM public.documents
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                """,
                (str(document_id), str(user_id)),
            )

            return cursor.fetchone()

        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None:
                connection.close()


@router.post("/upload", status_code=201)
async def upload_document(request: Request,
    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)
    bucket = get_documents_bucket(env)

    filename = safe_filename(
        request.headers.get("x-file-name", "")
    )

    category = request.headers.get(
        "x-document-category",
        "other",
    ).strip().lower()

    if category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail="Kategori dokumen tidak valid.",
        )

    mime_type = request.headers.get(
        "content-type",
        "",
    ).split(";")[0].strip().lower()

    content = await read_limited_request_body(request)

    validate_file_content(
        filename,
        mime_type,
        content,
    )

    file_hash = hashlib.sha256(content).hexdigest()

    document_id = uuid.uuid4()

    storage_key = (
        f"users/{user_id}/documents/"
        f"{document_id}/{filename}"
    )

    object_uploaded = False

    try:
        await bucket.put(
            storage_key,
            content,
            httpMetadata={
                "contentType": mime_type,
            },
        )

        object_uploaded = True

        async with db_lock:
            connection = None
            cursor = None

            try:
                connection = connect_memory_database(env)
                cursor = connection.cursor()

                cursor.execute(
                    """
                    INSERT INTO public.users (id)
                    VALUES (%s::uuid)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (str(user_id),),
                )

                cursor.execute(
                    """
                    INSERT INTO public.documents (
                        id,
                        user_id,
                        original_filename,
                        storage_key,
                        mime_type,
                        file_size,
                        sha256,
                        category,
                        processing_status
                    )
                    VALUES (
                        %s::uuid,
                        %s::uuid,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        'uploaded'
                    )
                    RETURNING
                        id::text,
                        original_filename,
                        mime_type,
                        file_size,
                        sha256,
                        category,
                        processing_status,
                        summary,
                        created_at,
                        updated_at,
                        processed_at,
                        extraction_error
                    """,
                    (
                        str(document_id),
                        str(user_id),
                        filename,
                        storage_key,
                        mime_type,
                        len(content),
                        file_hash,
                        category,
                    ),
                )

                row = cursor.fetchone()

                if row is None:
                    raise RuntimeError(
                        "Database tidak mengembalikan dokumen."
                    )

                connection.commit()

                return {
                    "success": True,
                    "message": "Dokumen berhasil diunggah.",
                    "document": serialize_document(row),
                }

            except Exception:
                if connection is not None:
                    connection.rollback()
                raise

            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None:
                    connection.close()

    except HTTPException:
        raise

    except Exception as exc:
        if object_uploaded:
            try:
                await bucket.delete(storage_key)
            except Exception as cleanup_error:
                print(
                    "Document R2 rollback error:",
                    type(cleanup_error).__name__,
                )

        print(
            "Document upload error:",
            type(exc).__name__,
            str(exc)[:200],
        )

        raise HTTPException(
            status_code=503,
            detail="Gagal menyimpan dokumen.",
        )


@router.get("")
async def list_documents(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    category: str | None = None,
    status: str | None = None,

    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)

    if category is not None and category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail="Kategori tidak valid.",
        )

    if status is not None and status not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Status pemrosesan tidak valid.",
        )

    conditions = ["user_id = %s::uuid"]
    params = [str(user_id)]

    if category is not None:
        conditions.append("category = %s")
        params.append(category)

    if status is not None:
        conditions.append("processing_status = %s")
        params.append(status)

    where_clause = " AND ".join(conditions)

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                f"""
                SELECT
                    id::text,
                    original_filename,
                    mime_type,
                    file_size,
                    sha256,
                    category,
                    processing_status,
                    summary,
                    created_at,
                    updated_at,
                    processed_at,
                    extraction_error
                FROM public.documents
                WHERE {where_clause}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )

            rows = cursor.fetchall()

            cursor.execute(
                f"""
                SELECT COUNT(*)
                FROM public.documents
                WHERE {where_clause}
                """,
                tuple(params),
            )

            total = cursor.fetchone()[0]

            return {
                "documents": [
                    serialize_document(row)
                    for row in rows
                ],
                "total": total,
                "limit": limit,
                "offset": offset,
            }

        except Exception as exc:
            print(
                "List documents error:",
                type(exc).__name__,
                str(exc)[:200],
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal mengambil daftar dokumen.",
            )

        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None:
                connection.close()


@router.get("/{document_id}/download")
async def download_document(
    document_id: UUID,
    request: Request,

    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)
    bucket = get_documents_bucket(env)

    row = await get_document_row(env, document_id, user_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Dokumen tidak ditemukan.",
        )

    storage_key = row[15]

    try:
        obj = await bucket.get(storage_key)

        if obj is None:
            raise HTTPException(
                status_code=404,
                detail="File asli tidak ditemukan di storage.",
            )

        array_buffer = await obj.arrayBuffer()
        content = r2_array_buffer_to_bytes(array_buffer)

        filename = row[1]
        fallback_name = (
            filename.encode("ascii", "ignore").decode("ascii")
            .replace('"', "")
            .replace("\\", "_")
        ) or "document"

        disposition = (
            f'attachment; filename="{fallback_name}"; '
            f"filename*=UTF-8''{quote(filename, safe='')}"
        )

        return Response(
            content=content,
            media_type=row[2],
            headers={
                "Content-Disposition": disposition,
                "Content-Length": str(len(content)),
            },
        )

    except HTTPException:
        raise

    except Exception as exc:
        print(
            "Document download error:",
            type(exc).__name__,
            str(exc)[:200],
        )

        raise HTTPException(
            status_code=503,
            detail="Gagal mengunduh dokumen.",
        )


@router.get("/{document_id}")
async def get_document(
    document_id: UUID,
    request: Request,

    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)

    row = await get_document_row(env, document_id, user_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Dokumen tidak ditemukan.",
        )

    cursor = None
    connection = None

    try:
        async with db_lock:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                SELECT
                    id::text,
                    task_type,
                    title,
                    description,
                    subject,
                    deadline_date,
                    deadline_text,
                    priority,
                    status,
                    confidence,
                    source_excerpt,
                    source_page,
                    created_at
                FROM public.document_tasks
                WHERE document_id = %s::uuid
                  AND user_id = %s::uuid
                ORDER BY deadline_date ASC NULLS LAST, created_at DESC
                """,
                (str(document_id), str(user_id)),
            )

            tasks = []

            for task in cursor.fetchall():
                tasks.append({
                    "id": task[0],
                    "task_type": task[1],
                    "title": task[2],
                    "description": task[3],
                    "subject": task[4],
                    "deadline_date": (
                        task[5].isoformat() if task[5] else None
                    ),
                    "deadline_text": task[6],
                    "priority": task[7],
                    "status": task[8],
                    "confidence": float(task[9]),
                    "source_excerpt": task[10],
                    "source_page": task[11],
                    "created_at": (
                        task[12].isoformat() if task[12] else None
                    ),
                })

        return {
            "document": {
                "id": row[0],
                "original_filename": row[1],
                "mime_type": row[2],
                "file_size": int(row[3]),
                "sha256": row[4],
                "category": row[5],
                "processing_status": row[6],
                "summary": row[7],
                "extracted_text": row[12],
                "extraction_data": row[13],
                "extraction_error": row[11],
                "page_count": row[14] if isinstance(row[14], int) else None,
                "created_at": row[8].isoformat() if row[8] else None,
                "updated_at": row[9].isoformat() if row[9] else None,
                "processed_at": row[10].isoformat() if row[10] else None,
            },
            "tasks": tasks,
        }

    except HTTPException:
        raise

    except Exception as exc:
        print(
            "Get document detail error:",
            type(exc).__name__,
            str(exc)[:200],
        )

        raise HTTPException(
            status_code=503,
            detail="Gagal mengambil detail dokumen.",
        )

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()


@router.delete("/{document_id}")
async def delete_document(
    document_id: UUID,
    request: Request,

    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)
    bucket = get_documents_bucket(env)

    row = await get_document_row(env, document_id, user_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Dokumen tidak ditemukan.",
        )

    storage_key = row[15]
    mime_type = row[2]

    original_content = None
    object_deleted = False

    try:
        obj = await bucket.get(storage_key)

        if obj is not None:
            original_content = r2_array_buffer_to_bytes(
                await obj.arrayBuffer()
            )

            await bucket.delete(storage_key)
            object_deleted = True

        async with db_lock:
            connection = None
            cursor = None

            try:
                connection = connect_memory_database(env)
                cursor = connection.cursor()

                cursor.execute(
                    """
                    DELETE FROM public.documents
                    WHERE id = %s::uuid
                      AND user_id = %s::uuid
                    """,
                    (str(document_id), str(user_id)),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        "Dokumen tidak berhasil dihapus dari database."
                    )

                connection.commit()

            except Exception:
                if connection is not None:
                    connection.rollback()
                raise

            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None:
                    connection.close()

        return {
            "success": True,
            "message": "Dokumen berhasil dihapus.",
            "document_id": str(document_id),
        }

    except Exception as exc:
        if object_deleted and original_content is not None:
            try:
                await bucket.put(
                    storage_key,
                    original_content,
                    httpMetadata={
                        "contentType": mime_type,
                    },
                )
            except Exception as restore_error:
                print(
                    "Document R2 restore error:",
                    type(restore_error).__name__,
                )

        print(
            "Document delete error:",
            type(exc).__name__,
            str(exc)[:200],
        )

        if isinstance(exc, HTTPException):
            raise

        raise HTTPException(
            status_code=503,
            detail="Gagal menghapus dokumen.",
        )

@router.post("/{document_id}/process")
async def process_document(
    document_id: UUID,
    request: Request,

    current_user: dict = Depends(get_current_user)):
    user_id = current_user["sub"]
    env = get_environment(request)
    bucket = get_documents_bucket(env)

    row = await get_document_row(env, document_id, user_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Dokumen tidak ditemukan.",
        )

    mime_type = row[2]

    if mime_type not in DOCUMENT_TYPES.values():
        raise HTTPException(
            status_code=415,
            detail="Format dokumen tidak didukung.",
        )

    if row[6] == "processing":
        raise HTTPException(
            status_code=409,
            detail="Dokumen sedang diproses.",
        )

    storage_key = row[15]

    # Tandai dokumen sedang diproses.
    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                UPDATE public.documents
                SET processing_status = 'processing',
                    extraction_error = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                  AND processing_status <> 'processing'
                """,
                (str(document_id), str(user_id)),
            )

            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409,
                    detail="Dokumen sedang diproses oleh request lain.",
                )

            connection.commit()

        except Exception:
            if connection is not None:
                connection.rollback()
            raise

        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None:
                connection.close()

    try:
        # Ambil dokumen asli dari R2.
        obj = await bucket.get(storage_key)

        if obj is None:
            raise RuntimeError(
                "File dokumen tidak ditemukan di R2."
            )

        file_content = r2_array_buffer_to_bytes(
            await obj.arrayBuffer()
        )

        # Gunakan OCR Workers AI untuk PDF.
        if mime_type == "application/pdf":
            from document_ocr import extract_pdf_with_ocr

            ai = getattr(env, "AI", None)

            if ai is None:
                raise RuntimeError(
                    "Workers AI binding tidak tersedia."
                )

            extraction = await extract_pdf_with_ocr(
                file_content,
                ai,
            )

        # DOCX dan TXT menggunakan parser yang sudah tersedia.
        else:
            from document_reader import read_document

            extraction = read_document(
                row[1],
                file_content,
            )

        extracted_text = extraction.get("text", "").strip()

        if not extracted_text:
            raise RuntimeError(
                "Dokumen tidak menghasilkan teks yang dapat diproses."
            )

        page_count = extraction.get("page_count")

        extraction_data = {
            "file_type": extraction.get("file_type"),
            "extraction_status": extraction.get("extraction_status"),
            "digital_pages": extraction.get("digital_pages", []),
            "ocr_pages": extraction.get("ocr_pages", []),
            "blocks": extraction.get("blocks", []),
            "metadata": extraction.get("metadata", {}),
        }

        import json

        # Simpan hasil ekstraksi agar tetap tersedia jika AI gagal.
        async with db_lock:
            connection = None
            cursor = None

            try:
                connection = connect_memory_database(env)
                cursor = connection.cursor()

                cursor.execute(
                    """
                    UPDATE public.documents
                    SET extracted_text = %s,
                        extraction_data = %s::jsonb,
                        page_count = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s::uuid
                      AND user_id = %s::uuid
                    """,
                    (
                        extracted_text,
                        json.dumps(extraction_data, ensure_ascii=False),
                        page_count,
                        str(document_id),
                        str(user_id),
                    ),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError("Hasil ekstraksi gagal disimpan.")

                connection.commit()

            except Exception:
                if connection is not None:
                    connection.rollback()
                raise

            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None:
                    connection.close()

        # Analisis dokumen menggunakan Workers AI.
        from document_intelligence import analyze_document

        ai = getattr(env, "AI", None)

        if ai is None:
            raise RuntimeError("Workers AI binding tidak tersedia.")

        # Klasifikasi akademik bersifat independen.
        # Kegagalannya tidak boleh menghentikan Document Intelligence.
        from academic_classifier import classify_academic_document

        try:
            academic_classification = await classify_academic_document(
                ai=ai,
                extracted_text=extracted_text,
                blocks=extraction.get("blocks", []),
            )
        except Exception as classification_error:
            print(
                "Academic classification error:",
                type(classification_error).__name__,
                str(classification_error)[:200],
            )
            academic_classification = {
                "category_code": None,
                "category_label": None,
                "status": "failed",
                "confidence": 0.0,
                "rationale": (
                    "Klasifikasi otomatis gagal. "
                    "Silakan tinjau dokumen."
                ),
                "evidence": [],
                "model": None,
            }

        extraction_data["academic_classification"] = (
            academic_classification
        )

        analysis = await analyze_document(
            ai=ai,
            extracted_text=extracted_text,
            blocks=extraction.get("blocks", []),
            filename=row[1],
            category=row[5],
        )

        extraction_data["document_intelligence"] = {
            "document_title": analysis["document_title"],
            "document_type": analysis["document_type"],
            "main_topics": analysis["main_topics"],
            "subject_or_context": analysis["subject_or_context"],
            "important_information": analysis["important_information"],
            "analysis_model": analysis["analysis_model"],
            "chunk_count": analysis["chunk_count"],
        }

        # Simpan ringkasan dan tugas dalam satu transaksi.
        from document_intelligence_store import (
            persist_document_analysis,
        )

        async with db_lock:
            connection = None
            cursor = None

            try:
                connection = connect_memory_database(env)
                cursor = connection.cursor()

                storage_result = persist_document_analysis(
                    cursor=cursor,
                    document_id=document_id,
                    user_id=user_id,
                    extracted_text=extracted_text,
                    page_count=page_count,
                    extraction_data=extraction_data,
                    analysis=analysis,
                )

                connection.commit()

            except Exception:
                if connection is not None:
                    connection.rollback()
                raise

            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None:
                    connection.close()

        return {
            "success": True,
            "message": "Dokumen berhasil diekstrak dan dianalisis.",
            "document_id": str(document_id),
            "file_type": extraction.get("file_type"),
            "page_count": page_count,
            "digital_pages": extraction_data["digital_pages"],
            "ocr_pages": extraction_data["ocr_pages"],
            "text_length": len(extracted_text),
            "summary": analysis["summary"],
            "tasks_detected": len(analysis["tasks"]),
            "tasks_inserted": storage_result["tasks_inserted"],
            "tasks_updated": storage_result["tasks_updated"],
            "analysis_model": analysis["analysis_model"],
            "academic_classification": academic_classification,
            "processing_status": "ready",
        }

    except Exception as exc:
        error_message = str(exc)[:1000]

        async with db_lock:
            connection = None
            cursor = None

            try:
                connection = connect_memory_database(env)
                cursor = connection.cursor()

                cursor.execute(
                    """
                    UPDATE public.documents
                    SET processing_status = 'failed',
                        extraction_error = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s::uuid
                      AND user_id = %s::uuid
                    """,
                    (
                        error_message,
                        str(document_id),
                        str(user_id),
                    ),
                )

                connection.commit()

            except Exception as db_error:
                if connection is not None:
                    connection.rollback()

                print(
                    "Document failure status update error:",
                    type(db_error).__name__,
                    str(db_error)[:200],
                )

            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None:
                    connection.close()

        print(
            "Document processing error:",
            type(exc).__name__,
            str(exc)[:200],
        )

        raise HTTPException(
            status_code=422,
            detail="Gagal memproses dokumen.",
        )
