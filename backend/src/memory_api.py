import asyncio
import hashlib
import json
import uuid
from typing import Literal
from uuid import UUID

import pg8000.dbapi

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from auth import get_current_user
from pydantic import BaseModel, Field


DEFAULT_USER_ID = "00000000-0000-4000-8000-000000000001"

router = APIRouter()

# Dibagikan dengan main.py agar semua operasi pg8000
# dalam module ini menggunakan lock yang sama.
db_lock = asyncio.Lock()


class MemoryCreate(BaseModel):
    category: Literal[
        "profile",
        "preference",
        "project",
        "goal",
        "fact",
        "other"
    ]

    content: str = Field(min_length=1, max_length=2000)

    confidence: float = Field(
        default=1.0,
        ge=0,
        le=1
    )


class MemoryUpdate(BaseModel):
    category: Literal[
        "profile",
        "preference",
        "project",
        "goal",
        "fact",
        "other"
    ] | None = None

    content: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000
    )

    confidence: float | None = Field(
        default=None,
        ge=0,
        le=1
    )


def connect_memory_database(env):
    hd = env.HYPERDRIVE
    host = str(hd.host)

    return pg8000.dbapi.connect(
        host=host,
        port=int(hd.port),
        user=str(hd.user),
        password=str(hd.password),
        database=str(hd.database),
        ssl_context=host.lower().endswith(".neon.tech"),
        timeout=45
    )


def serialize_memory(row):
    return {
        "id": row[0],
        "category": row[1],
        "content": row[2],
        "confidence": float(row[3]),
        "created_at": row[4].isoformat() if row[4] else None,
        "updated_at": row[5].isoformat() if row[5] else None
    }


def get_environment(request):
    env = request.scope.get("env")

    if env is None:
        raise HTTPException(
            status_code=503,
            detail="Cloudflare environment tidak tersedia."
        )

    return env


@router.get("/memories")
async def list_memories(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["sub"]
    env = get_environment(request)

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
                    category,
                    content,
                    confidence,
                    created_at,
                    updated_at
                FROM memories
                WHERE user_id = %s::uuid
                  AND deleted_at IS NULL
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (user_id, limit)
            )

            rows = cursor.fetchall()

            return {
                "memories": [
                    serialize_memory(row)
                    for row in rows
                ],
                "total": len(rows)
            }

        except Exception as exc:
            print(
                "List memories error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal mengambil memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.post("/memories")
async def create_memory(
    payload: MemoryCreate,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["sub"]
    env = get_environment(request)
    memory_id = uuid.uuid4()

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                INSERT INTO memories
                    (id, user_id, category, content, confidence)
                VALUES
                    (%s::uuid, %s::uuid, %s, %s, %s)
                RETURNING
                    id::text,
                    category,
                    content,
                    confidence,
                    created_at,
                    updated_at
                """,
                (
                    str(memory_id),
                    user_id,
                    payload.category,
                    payload.content.strip(),
                    payload.confidence
                )
            )

            row = cursor.fetchone()

            # Audit hanya menyimpan metadata kategori,
            # tidak menyalin isi memory.
            cursor.execute(
                """
                INSERT INTO audit_logs
                    (id, user_id, action, entity_type, entity_id, metadata)
                VALUES
                    (%s::uuid, %s::uuid, 'create',
                     'memory', %s::uuid, %s::jsonb)
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    str(memory_id),
                    json.dumps({
                        "category": payload.category
                    })
                )
            )

            connection.commit()

            return {
                **serialize_memory(row),
                "status": "created"
            }

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            print(
                "Create memory error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal menyimpan memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.patch("/memories/{memory_id}")
async def update_memory(
    memory_id: UUID,
    payload: MemoryUpdate,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["sub"]
    env = get_environment(request)

    changes = payload.model_dump(exclude_unset=True)

    if not changes:
        raise HTTPException(
            status_code=400,
            detail="Tidak ada perubahan yang diberikan."
        )

    if any(value is None for value in changes.values()):
        raise HTTPException(
            status_code=400,
            detail="Nilai memory tidak boleh null."
        )

    allowed_fields = {
        "category",
        "content",
        "confidence"
    }

    if not set(changes).issubset(allowed_fields):
        raise HTTPException(
            status_code=400,
            detail="Field perubahan tidak diizinkan."
        )

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            set_parts = []
            values = []

            for key, value in changes.items():
                set_parts.append(f"{key} = %s")

                if key == "content":
                    value = value.strip()

                values.append(value)

            set_parts.append(
                "updated_at = CURRENT_TIMESTAMP"
            )

            query = f"""
                UPDATE memories
                SET {", ".join(set_parts)}
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                  AND deleted_at IS NULL
                RETURNING
                    id::text,
                    category,
                    content,
                    confidence,
                    created_at,
                    updated_at
            """

            values.extend([
                str(memory_id),
                user_id
            ])

            cursor.execute(query, tuple(values))
            row = cursor.fetchone()

            if row is None:
                connection.rollback()

                raise HTTPException(
                    status_code=404,
                    detail="Memory tidak ditemukan."
                )

            # Audit hanya mencatat nama field yang diperbarui.
            cursor.execute(
                """
                INSERT INTO audit_logs
                    (id, user_id, action, entity_type, entity_id, metadata)
                VALUES
                    (%s::uuid, %s::uuid, 'update',
                     'memory', %s::uuid, %s::jsonb)
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    str(memory_id),
                    json.dumps({
                        "updated_fields": sorted(changes.keys())
                    })
                )
            )

            connection.commit()

            return {
                **serialize_memory(row),
                "status": "updated"
            }

        except HTTPException:
            raise

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            print(
                "Update memory error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal memperbarui memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["sub"]
    env = get_environment(request)

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                SELECT category
                FROM memories
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (str(memory_id), user_id)
            )

            row = cursor.fetchone()

            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Memory tidak ditemukan."
                )

            # Simpan audit metadata sebelum penghapusan.
            cursor.execute(
                """
                INSERT INTO audit_logs
                    (id, user_id, action, entity_type, entity_id, metadata)
                VALUES
                    (%s::uuid, %s::uuid, 'delete',
                     'memory', %s::uuid, %s::jsonb)
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    str(memory_id),
                    json.dumps({
                        "category": row[0],
                        "deletion_type": "permanent"
                    })
                )
            )

            # Hapus memory secara permanen.
            cursor.execute(
                """
                DELETE FROM memories
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                """,
                (str(memory_id), user_id)
            )

            connection.commit()

            return {
                "status": "deleted",
                "memory_id": str(memory_id),
                "deletion_type": "permanent"
            }

        except HTTPException:
            if connection is not None:
                connection.rollback()
            raise

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            print(
                "Delete memory error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal menghapus memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


# =====================================================
# MEMORY SUGGESTION HISTORY
# =====================================================

def serialize_suggestion(row):
    return {
        "id": row[0],
        "conversation_id": row[1],
        "action": row[2],
        "target_memory_id": row[3],
        "category": row[4],
        "content": row[5],
        "previous_content": row[6],
        "reason": row[7],
        "confidence": float(row[8]),
        "status": row[9],
        "resolved_memory_id": row[10],
        "created_at": row[11].isoformat() if row[11] else None,
        "resolved_at": row[12].isoformat() if row[12] else None
    }


def suggestion_dedupe_key(
    action,
    target_memory_id,
    category,
    content
):
    normalized = " ".join(content.casefold().split())

    raw = "|".join([
        action,
        str(target_memory_id or ""),
        category,
        normalized
    ])

    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()


async def save_memory_suggestion(
    env,
    user_id,
    conversation_id,
    suggestion
):
    """
    Menyimpan usulan AI ke riwayat.
    Fungsi ini TIDAK mengubah tabel memories.
    """

    action = suggestion.get("action")
    category = suggestion.get("category")
    content = suggestion.get("content")
    target_id = suggestion.get("target_memory_id")
    previous_content = suggestion.get("previous_content")
    reason = suggestion.get("reason", "")
    confidence = float(suggestion.get("confidence", 0))

    allowed_actions = {
        "create",
        "update",
        "conflict",
        "duplicate"
    }

    allowed_categories = {
        "profile",
        "preference",
        "project",
        "goal",
        "fact",
        "other"
    }

    if action not in allowed_actions:
        raise ValueError("Action memory tidak valid.")

    if category not in allowed_categories:
        raise ValueError("Kategori memory tidak valid.")

    if not isinstance(content, str):
        raise ValueError("Isi suggestion tidak valid.")

    content = content.strip()

    if len(content) < 10 or len(content) > 2000:
        raise ValueError("Panjang suggestion tidak valid.")

    if not 0 <= confidence <= 1:
        raise ValueError("Confidence tidak valid.")

    if action == "create":
        if target_id is not None or previous_content is not None:
            raise ValueError("Target create tidak valid.")

    elif action in {"update", "conflict", "duplicate"}:
        if not target_id:
            raise ValueError("Target memory wajib tersedia.")

        target_id = str(UUID(str(target_id)))

    if action in {"update", "conflict"}:
        if not isinstance(previous_content, str):
            raise ValueError("Snapshot memory lama wajib tersedia.")

    if action == "duplicate":
        previous_content = None

    if action == "create":
        previous_content = None

    if not isinstance(reason, str):
        reason = ""

    status = "duplicate" if action == "duplicate" else "pending"

    dedupe_key = suggestion_dedupe_key(
        action,
        target_id,
        category,
        content
    )

    suggestion_id = uuid.uuid4()

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                INSERT INTO memory_suggestions (
                    id,
                    user_id,
                    conversation_id,
                    action,
                    target_memory_id,
                    category,
                    content,
                    previous_content,
                    reason,
                    confidence,
                    dedupe_key,
                    status
                )
                VALUES (
                    %s::uuid,
                    %s::uuid,
                    %s::uuid,
                    %s,
                    %s::uuid,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s
                )
                ON CONFLICT (user_id, dedupe_key)
                    WHERE status = 'pending'
                DO UPDATE SET
                    conversation_id = EXCLUDED.conversation_id,
                    content = EXCLUDED.content,
                    previous_content = EXCLUDED.previous_content,
                    reason = EXCLUDED.reason,
                    confidence = EXCLUDED.confidence
                RETURNING
                    id::text,
                    conversation_id::text,
                    action,
                    target_memory_id::text,
                    category,
                    content,
                    previous_content,
                    reason,
                    confidence,
                    status,
                    resolved_memory_id::text,
                    created_at,
                    resolved_at
                """,
                (
                    str(suggestion_id),
                    user_id,
                    str(conversation_id),
                    action,
                    target_id,
                    category,
                    content,
                    previous_content,
                    reason[:500],
                    confidence,
                    dedupe_key,
                    status
                )
            )

            row = cursor.fetchone()

            if row is None:
                raise RuntimeError(
                    "Database tidak mengembalikan suggestion."
                )

            connection.commit()

            return serialize_suggestion(row)

        except Exception:
            if connection is not None:
                connection.rollback()
            raise

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.get("/memory-suggestions")
async def list_memory_suggestions(
    request: Request,
    status: Literal[
        "pending",
        "approved",
        "rejected",
        "duplicate"
    ] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["sub"]
    env = get_environment(request)

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            query = """
                SELECT
                    id::text,
                    conversation_id::text,
                    action,
                    target_memory_id::text,
                    category,
                    content,
                    previous_content,
                    reason,
                    confidence,
                    status,
                    resolved_memory_id::text,
                    created_at,
                    resolved_at
                FROM memory_suggestions
                WHERE user_id = %s::uuid
            """

            params = [user_id]

            if status is not None:
                query += " AND status = %s"
                params.append(status)

            query += """
                ORDER BY created_at DESC
                LIMIT %s
            """

            params.append(limit)

            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()

            suggestions = [
                serialize_suggestion(row)
                for row in rows
            ]

            return {
                "suggestions": suggestions,
                "total": len(suggestions)
            }

        except Exception as exc:
            print(
                "List memory suggestions error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal mengambil riwayat saran memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.post("/memory-suggestions/{suggestion_id}/approve")
async def approve_memory_suggestion(
    suggestion_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["sub"]
    env = get_environment(request)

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
                    action,
                    target_memory_id::text,
                    category,
                    content,
                    previous_content,
                    confidence,
                    status
                FROM memory_suggestions
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                FOR UPDATE
                """,
                (
                    str(suggestion_id),
                    user_id
                )
            )

            row = cursor.fetchone()

            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Suggestion tidak ditemukan."
                )

            (
                suggestion_id_text,
                action,
                target_memory_id,
                category,
                content,
                previous_content,
                confidence,
                status
            ) = row

            if status != "pending":
                raise HTTPException(
                    status_code=409,
                    detail="Suggestion sudah diproses sebelumnya."
                )

            memory_id = None

            if action == "create":
                memory_id = uuid.uuid4()

                cursor.execute(
                    """
                    INSERT INTO memories (
                        id,
                        user_id,
                        category,
                        content,
                        confidence
                    )
                    VALUES (
                        %s::uuid,
                        %s::uuid,
                        %s,
                        %s,
                        %s
                    )
                    RETURNING id::text
                    """,
                    (
                        str(memory_id),
                        user_id,
                        category,
                        content,
                        confidence
                    )
                )

                created_row = cursor.fetchone()

                if created_row is None:
                    raise RuntimeError(
                        "Memory baru gagal dibuat."
                    )

                memory_id = created_row[0]

            elif action in {"update", "conflict"}:
                cursor.execute(
                    """
                    SELECT content
                    FROM memories
                    WHERE id = %s::uuid
                      AND user_id = %s::uuid
                      AND deleted_at IS NULL
                    FOR UPDATE
                    """,
                    (
                        target_memory_id,
                        user_id
                    )
                )

                current_row = cursor.fetchone()

                if current_row is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Memory target tidak lagi tersedia."
                    )

                # Cegah usulan lama menimpa perubahan yang lebih baru.
                if current_row[0] != previous_content:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Memory sudah berubah sejak usulan dibuat. "
                            "Muat ulang dan buat usulan baru."
                        )
                    )

                cursor.execute(
                    """
                    UPDATE memories
                    SET
                        category = %s,
                        content = %s,
                        confidence = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s::uuid
                      AND user_id = %s::uuid
                      AND deleted_at IS NULL
                    RETURNING id::text
                    """,
                    (
                        category,
                        content,
                        confidence,
                        target_memory_id,
                        user_id
                    )
                )

                updated_row = cursor.fetchone()

                if updated_row is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Memory target gagal diperbarui."
                    )

                memory_id = updated_row[0]

            else:
                raise HTTPException(
                    status_code=409,
                    detail="Jenis suggestion tidak dapat disetujui."
                )

            # Tandai suggestion sebagai approved dalam transaksi yang sama.
            cursor.execute(
                """
                UPDATE memory_suggestions
                SET
                    status = 'approved',
                    resolved_memory_id = %s::uuid,
                    resolved_at = CURRENT_TIMESTAMP
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                  AND status = 'pending'
                RETURNING id::text
                """,
                (
                    memory_id,
                    suggestion_id_text,
                    user_id
                )
            )

            approved_row = cursor.fetchone()

            if approved_row is None:
                raise HTTPException(
                    status_code=409,
                    detail="Status suggestion sudah berubah."
                )

            audit_action = "create" if action == "create" else "update"

            cursor.execute(
                """
                INSERT INTO audit_logs (
                    id,
                    user_id,
                    action,
                    entity_type,
                    entity_id,
                    metadata
                )
                VALUES (
                    %s::uuid,
                    %s::uuid,
                    %s,
                    'memory',
                    %s::uuid,
                    %s::jsonb
                )
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    audit_action,
                    memory_id,
                    json.dumps({
                        "source": "memory_suggestion",
                        "suggestion_id": suggestion_id_text,
                        "category": category
                    })
                )
            )

            connection.commit()

            return {
                "status": "approved",
                "action": action,
                "suggestion_id": suggestion_id_text,
                "memory_id": str(memory_id)
            }

        except HTTPException:
            if connection is not None:
                connection.rollback()
            raise

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            print(
                "Approve memory suggestion error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal menyetujui saran memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()


@router.post("/memory-suggestions/{suggestion_id}/reject")
async def reject_memory_suggestion(
    suggestion_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["sub"]
    env = get_environment(request)

    async with db_lock:
        connection = None
        cursor = None

        try:
            connection = connect_memory_database(env)
            cursor = connection.cursor()

            cursor.execute(
                """
                SELECT action, category, status
                FROM memory_suggestions
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                FOR UPDATE
                """,
                (
                    str(suggestion_id),
                    user_id
                )
            )

            row = cursor.fetchone()

            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Suggestion tidak ditemukan."
                )

            action, category, status = row

            if status != "pending":
                raise HTTPException(
                    status_code=409,
                    detail="Suggestion sudah diproses sebelumnya."
                )

            cursor.execute(
                """
                UPDATE memory_suggestions
                SET
                    status = 'rejected',
                    resolved_at = CURRENT_TIMESTAMP
                WHERE id = %s::uuid
                  AND user_id = %s::uuid
                  AND status = 'pending'
                RETURNING id::text
                """,
                (
                    str(suggestion_id),
                    user_id
                )
            )

            rejected_row = cursor.fetchone()

            if rejected_row is None:
                raise HTTPException(
                    status_code=409,
                    detail="Suggestion sudah berubah status."
                )

            # Audit tidak menyimpan isi suggestion.
            cursor.execute(
                """
                INSERT INTO audit_logs (
                    id,
                    user_id,
                    action,
                    entity_type,
                    entity_id,
                    metadata
                )
                VALUES (
                    %s::uuid,
                    %s::uuid,
                    'reject',
                    'memory_suggestion',
                    %s::uuid,
                    %s::jsonb
                )
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    str(suggestion_id),
                    json.dumps({
                        "action": action,
                        "category": category
                    })
                )
            )

            connection.commit()

            return {
                "status": "rejected",
                "suggestion_id": str(suggestion_id)
            }

        except HTTPException:
            if connection is not None:
                connection.rollback()
            raise

        except Exception as exc:
            if connection is not None:
                connection.rollback()

            print(
                "Reject memory suggestion error:",
                type(exc).__name__,
                str(exc)
            )

            raise HTTPException(
                status_code=503,
                detail="Gagal menolak saran memory."
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None:
                connection.close()
