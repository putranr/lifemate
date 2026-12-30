import re
import json


def _normalize(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _date_key(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _task_key(task):
    deadline_date = _date_key(task.get("deadline_date"))
    deadline_text = _normalize(task.get("deadline_text"))

    if deadline_date:
        deadline_identity = ("date", deadline_date)
    elif deadline_text:
        deadline_identity = ("text", deadline_text)
    else:
        deadline_identity = ("none", "")

    return (
        _normalize(task["title"]),
        *deadline_identity,
    )


def persist_document_analysis(
    cursor,
    document_id,
    user_id,
    extracted_text,
    page_count,
    extraction_data,
    analysis,
):
    """
    Persist document analysis and task records.

    The caller owns the database transaction and must commit or rollback.
    Existing task statuses are intentionally preserved.
    """

    cursor.execute(
        """
        SELECT
            id::text,
            task_type,
            title,
            deadline_date,
            deadline_text,
            status
        FROM public.document_tasks
        WHERE document_id = %s::uuid
          AND user_id = %s::uuid
        ORDER BY created_at ASC
        """,
        (str(document_id), str(user_id)),
    )

    existing_rows = cursor.fetchall()
    existing_by_key = {}

    for row in existing_rows:
        key = _task_key({
            "task_type": row[1],
            "title": row[2],
            "deadline_date": row[3],
            "deadline_text": row[4],
        })
        existing_by_key.setdefault(key, []).append(row)

    inserted = 0
    updated = 0

    for task in analysis.get("tasks", []):
        key = _task_key(task)
        matches = existing_by_key.get(key, [])

        if matches:
            existing = matches.pop(0)

            cursor.execute(
                """
                UPDATE public.document_tasks
                SET
                    task_type = %s,
                    description = %s,
                    subject = %s,
                    deadline_date = %s,
                    deadline_text = %s,
                    priority = %s,
                    confidence = %s,
                    source_excerpt = %s,
                    source_page = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s::uuid
                  AND document_id = %s::uuid
                  AND user_id = %s::uuid
                """,
                (
                    task["task_type"],
                    task["description"],
                    task["subject"],
                    task["deadline_date"],
                    task["deadline_text"],
                    task["priority"],
                    task["confidence"],
                    task["source_excerpt"],
                    task["source_page"],
                    existing[0],
                    str(document_id),
                    str(user_id),
                ),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    "Tugas dokumen gagal diperbarui."
                )

            updated += 1

        else:
            cursor.execute(
                """
                INSERT INTO public.document_tasks (
                    document_id,
                    user_id,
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
                    source_page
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
                    %s,
                    'pending',
                    %s,
                    %s,
                    %s
                )
                """,
                (
                    str(document_id),
                    str(user_id),
                    task["task_type"],
                    task["title"],
                    task["description"],
                    task["subject"],
                    task["deadline_date"],
                    task["deadline_text"],
                    task["priority"],
                    task["confidence"],
                    task["source_excerpt"],
                    task["source_page"],
                ),
            )

            inserted += 1

    cursor.execute(
        """
        UPDATE public.documents
        SET
            extracted_text = %s,
            summary = %s,
            extraction_data = %s::jsonb,
            page_count = %s,
            processing_status = 'ready',
            extraction_error = NULL,
            processed_at = CURRENT_TIMESTAMP,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = %s::uuid
          AND user_id = %s::uuid
        """,
        (
            extracted_text,
            analysis["summary"],
            json.dumps(extraction_data, ensure_ascii=False),
            page_count,
            str(document_id),
            str(user_id),
        ),
    )

    if cursor.rowcount != 1:
        raise RuntimeError(
            "Hasil analisis dokumen gagal disimpan."
        )

    return {
        "tasks_inserted": inserted,
        "tasks_updated": updated,
        "summary": analysis["summary"],
    }
