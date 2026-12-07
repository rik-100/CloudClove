import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.db import get_pool

logger = logging.getLogger(__name__)


def validate_uuid(value: str | None, field_name: str = "id") -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    try:
        return str(uuid.UUID(cleaned))
    except ValueError as err:
        raise ValueError(f"Invalid {field_name} format: expected UUID.") from err


async def get_document_indexing_status(file_id: str) -> dict[str, Any]:
    """Retrieve chunk count and lifecycle indexing status for a file."""
    if not file_id:
        return {
            "isIndexed": False,
            "chunkCount": 0,
            "status": "pending",
            "numPages": None,
            "modalityCounts": {},
            "errorMessage": None,
            "updatedAt": None,
        }

    validated_id = validate_uuid(file_id, "fileId")
    pool = get_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT COUNT(*)::int FROM document_chunks WHERE file_id = %s",
                (validated_id,),
            )
            count_row = await cur.fetchone()
            chunk_count = int(count_row[0]) if count_row else 0

            await cur.execute(
                """
                SELECT status, num_pages, chunk_count, modality_counts, error_message, updated_at
                FROM document_index_status
                WHERE file_id = %s
                """,
                (validated_id,),
            )
            status_row = await cur.fetchone()

    if status_row:
        status_val = status_row[0] or ("completed" if chunk_count > 0 else "pending")
        is_indexed = chunk_count > 0 and status_val == "completed"
        # Backward compatibility: if chunks exist from before status table was introduced
        if chunk_count > 0 and status_val not in ("processing", "failed"):
            is_indexed = True
        return {
            "isIndexed": is_indexed,
            "chunkCount": chunk_count,
            "status": status_val,
            "numPages": status_row[1],
            "modalityCounts": status_row[3] or {},
            "errorMessage": status_row[4],
            "updatedAt": status_row[5].isoformat() if status_row[5] else None,
        }

    return {
        "isIndexed": chunk_count > 0,
        "chunkCount": chunk_count,
        "status": "completed" if chunk_count > 0 else "pending",
        "numPages": None,
        "modalityCounts": {},
        "errorMessage": None,
        "updatedAt": None,
    }


def is_processing_stale(updated_at_iso: str | None) -> bool:
    if not updated_at_iso:
        return True
    settings = get_settings()
    try:
        dt = datetime.fromisoformat(updated_at_iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.stale_processing_minutes)
        return dt < cutoff
    except Exception:
        return True


async def upsert_index_status(
    *,
    file_id: str,
    status: str,
    num_pages: int | None = None,
    chunk_count: int = 0,
    modality_counts: dict[str, int] | None = None,
    extraction_errors: list[dict[str, Any]] | None = None,
    error_message: str | None = None,
    mark_started: bool = False,
    mark_completed: bool = False,
) -> None:
    """Persist ingestion lifecycle state into document_index_status."""
    validated_id = validate_uuid(file_id, "fileId")
    pool = get_pool()
    now = datetime.now(timezone.utc)
    started_at = now if mark_started else None
    completed_at = now if mark_completed else None

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO document_index_status (
                    file_id,
                    status,
                    num_pages,
                    chunk_count,
                    modality_counts,
                    extraction_errors,
                    error_message,
                    started_at,
                    completed_at,
                    updated_at
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (file_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    num_pages = COALESCE(EXCLUDED.num_pages, document_index_status.num_pages),
                    chunk_count = EXCLUDED.chunk_count,
                    modality_counts = EXCLUDED.modality_counts,
                    extraction_errors = EXCLUDED.extraction_errors,
                    error_message = EXCLUDED.error_message,
                    started_at = COALESCE(EXCLUDED.started_at, document_index_status.started_at),
                    completed_at = COALESCE(EXCLUDED.completed_at, document_index_status.completed_at),
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    validated_id,
                    status,
                    num_pages,
                    chunk_count,
                    json.dumps(modality_counts or {}),
                    json.dumps(extraction_errors or []),
                    error_message,
                    started_at,
                    completed_at,
                    now,
                ),
            )
        await conn.commit()
