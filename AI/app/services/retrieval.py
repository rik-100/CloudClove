import logging
import re
from typing import Any

from pgvector import Vector

from app.config import get_settings
from app.db import get_pool
from app.services.index_status_service import get_document_indexing_status, validate_uuid

logger = logging.getLogger(__name__)


async def verify_retrieval_scope(
    file_id: str | None = None,
    folder_id: str | None = None,
    owner_id: str | None = None,
) -> dict[str, Any]:
    """
    Validate file/folder/owner scope, prevent cross-user retrieval,
    and verify that requested documents are indexed.
    """
    v_file_id = validate_uuid(file_id, "fileId")
    v_folder_id = validate_uuid(folder_id, "folderId")
    v_owner_id = validate_uuid(owner_id, "ownerId")

    if not v_file_id and not v_folder_id and not v_owner_id:
        raise ValueError("fileId, folderId, or ownerId is required to query documents.")

    pool = get_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            if v_file_id:
                await cur.execute(
                    """
                    SELECT id::text, name, owner_id::text, is_trashed
                    FROM files
                    WHERE id = %s
                    """,
                    (v_file_id,),
                )
                row = await cur.fetchone()
                if not row or row[3] is True:
                    raise ValueError("Requested file was not found or is in Trash.")
                if v_owner_id and row[2] != v_owner_id:
                    raise ValueError("Access denied: you do not have permission to query this file.")

                status_info = await get_document_indexing_status(v_file_id)
                if not status_info["isIndexed"]:
                    raise ValueError(
                        "This document has not been indexed yet. Ingestion is required before chatting."
                    )
                return {
                    "file_id": v_file_id,
                    "folder_id": v_folder_id,
                    "owner_id": v_owner_id,
                    "resolved_file_names": {v_file_id: row[1]},
                }

            if v_folder_id:
                await cur.execute(
                    """
                    SELECT id::text, owner_id::text, is_trashed
                    FROM folders
                    WHERE id = %s
                    """,
                    (v_folder_id,),
                )
                folder_row = await cur.fetchone()
                if not folder_row or folder_row[2] is True:
                    raise ValueError("Requested folder was not found or is in Trash.")
                if v_owner_id and folder_row[1] != v_owner_id:
                    raise ValueError("Access denied: you do not have permission to query this folder.")

                # Enforce folder owner boundary if caller omitted owner_id
                effective_owner = v_owner_id or folder_row[1]
                await cur.execute(
                    """
                    SELECT COUNT(*)::int
                    FROM document_chunks dc
                    JOIN files f ON f.id = dc.file_id
                    WHERE f.owner_id = %s
                      AND f.is_trashed = false
                      AND (
                          f.folder_id = %s
                          OR f.folder_id IN (
                              SELECT id FROM folders
                              WHERE %s = ANY(path) AND owner_id = %s AND is_trashed = false
                          )
                      )
                    """,
                    (effective_owner, v_folder_id, v_folder_id, effective_owner),
                )
                cnt_row = await cur.fetchone()
                if not cnt_row or int(cnt_row[0]) == 0:
                    raise ValueError("No indexed PDF documents found in this folder.")
                return {
                    "file_id": None,
                    "folder_id": v_folder_id,
                    "owner_id": effective_owner,
                    "resolved_file_names": {},
                }

            # Owner-wide scope
            await cur.execute(
                """
                SELECT COUNT(*)::int
                FROM document_chunks dc
                JOIN files f ON f.id = dc.file_id
                WHERE f.owner_id = %s AND f.is_trashed = false
                """,
                (v_owner_id,),
            )
            cnt_row = await cur.fetchone()
            if not cnt_row or int(cnt_row[0]) == 0:
                raise ValueError("No indexed documents found for this user.")
            return {
                "file_id": None,
                "folder_id": None,
                "owner_id": v_owner_id,
                "resolved_file_names": {},
            }


def _build_scope_clause(
    file_id: str | None,
    folder_id: str | None,
    owner_id: str | None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = ["f.is_trashed = false"]
    params: list[Any] = []

    if file_id:
        clauses.append("dc.file_id = %s")
        params.append(file_id)
    if folder_id:
        clauses.append(
            "(f.folder_id = %s OR f.folder_id IN (SELECT id FROM folders WHERE %s = ANY(path) AND is_trashed = false))"
        )
        params.extend([folder_id, folder_id])
    if owner_id:
        clauses.append("f.owner_id = %s")
        params.append(owner_id)

    if not file_id and not folder_id and not owner_id:
        raise ValueError("At least one scope (file_id, folder_id, or owner_id) is required for retrieval.")

    return " AND ".join(clauses), params


def _row_to_chunk(
    row: tuple,
    similarity: float = 0.0,
    bm25_score: float = 0.0,
) -> dict[str, Any]:
    metadata = row[6] or {}
    return {
        "id": row[0],
        "fileId": row[1],
        "chunkIndex": int(row[2]),
        "pageNumber": int(row[3] or metadata.get("pageNumber") or 1),
        "modality": row[4] or metadata.get("modality") or "text",
        "content": row[5],
        "metadata": metadata,
        "s3Key": row[7] or metadata.get("s3Key"),
        "fileName": row[8] or metadata.get("fileName") or "",
        "similarity": float(similarity),
        "bm25Score": float(bm25_score),
    }


async def dense_retrieve(
    query_embedding: list[float],
    file_id: str | None = None,
    folder_id: str | None = None,
    owner_id: str | None = None,
    top_k: int | None = None,
) -> list[dict[str, Any]]:
    """Dense vector similarity retrieval using PostgreSQL pgvector cosine distance."""
    settings = get_settings()
    limit = top_k or settings.hybrid_candidate_k or 15
    scope_sql, scope_params = _build_scope_clause(file_id, folder_id, owner_id)
    query_vec = Vector(query_embedding)
    pool = get_pool()

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"""
                SELECT
                    dc.id::text,
                    dc.file_id::text,
                    dc.chunk_index,
                    dc.page_number,
                    dc.modality,
                    dc.content,
                    dc.metadata,
                    dc.s3_key,
                    f.name AS file_name,
                    1 - (dc.embedding <=> %s) AS similarity
                FROM document_chunks dc
                JOIN files f ON f.id = dc.file_id
                WHERE {scope_sql} AND dc.embedding IS NOT NULL
                ORDER BY dc.embedding <=> %s ASC
                LIMIT %s
                """,
                tuple([query_vec, *scope_params, query_vec, limit]),
            )
            rows = await cur.fetchall()

    results: list[dict[str, Any]] = []
    for rank, row in enumerate(rows, start=1):
        chunk = _row_to_chunk(row, similarity=float(row[9] or 0.0))
        chunk["denseRank"] = rank
        results.append(chunk)
    return results


async def sparse_retrieve(
    query_text: str,
    file_id: str | None = None,
    folder_id: str | None = None,
    owner_id: str | None = None,
    top_k: int | None = None,
) -> list[dict[str, Any]]:
    """Sparse lexical Full-Text Search across all modality textual representations."""
    cleaned_query = (query_text or "").strip()
    if not cleaned_query:
        return []

    settings = get_settings()
    limit = top_k or settings.hybrid_candidate_k or 15
    scope_sql, scope_params = _build_scope_clause(file_id, folder_id, owner_id)
    pool = get_pool()

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"""
                SELECT
                    dc.id::text,
                    dc.file_id::text,
                    dc.chunk_index,
                    dc.page_number,
                    dc.modality,
                    dc.content,
                    dc.metadata,
                    dc.s3_key,
                    f.name AS file_name,
                    ts_rank_cd(
                        to_tsvector('english', coalesce(dc.content, '')),
                        websearch_to_tsquery('english', %s)
                    ) AS bm25_score
                FROM document_chunks dc
                JOIN files f ON f.id = dc.file_id
                WHERE {scope_sql}
                  AND to_tsvector('english', coalesce(dc.content, '')) @@ websearch_to_tsquery('english', %s)
                ORDER BY bm25_score DESC
                LIMIT %s
                """,
                tuple([cleaned_query, *scope_params, cleaned_query, limit]),
            )
            rows = await cur.fetchall()

            # Fallback to OR-based tsquery if strict AND websearch yields zero matches for multi-word queries
            if not rows:
                tokens = [t for t in re.findall(r"[A-Za-z0-9_]+", cleaned_query) if len(t) >= 2]
                if tokens:
                    or_query = " OR ".join(tokens[:12])
                    await cur.execute(
                        f"""
                        SELECT
                            dc.id::text,
                            dc.file_id::text,
                            dc.chunk_index,
                            dc.page_number,
                            dc.modality,
                            dc.content,
                            dc.metadata,
                            dc.s3_key,
                            f.name AS file_name,
                            ts_rank_cd(
                                to_tsvector('english', coalesce(dc.content, '')),
                                websearch_to_tsquery('english', %s)
                            ) AS bm25_score
                        FROM document_chunks dc
                        JOIN files f ON f.id = dc.file_id
                        WHERE {scope_sql}
                          AND to_tsvector('english', coalesce(dc.content, '')) @@ websearch_to_tsquery('english', %s)
                        ORDER BY bm25_score DESC
                        LIMIT %s
                        """,
                        tuple([or_query, *scope_params, or_query, limit]),
                    )
                    rows = await cur.fetchall()

    results: list[dict[str, Any]] = []
    for rank, row in enumerate(rows, start=1):
        chunk = _row_to_chunk(row, bm25_score=float(row[9] or 0.0))
        chunk["sparseRank"] = rank
        results.append(chunk)
    return results


def reciprocal_rank_fusion(
    dense_results: list[dict[str, Any]],
    sparse_results: list[dict[str, Any]],
    k: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Combine dense and sparse rankings using Reciprocal Rank Fusion:
    RRF(d) = sum(1 / (k + rank(d)))
    """
    settings = get_settings()
    rrf_k = float(k if k is not None else settings.rrf_k)
    max_candidates = limit or settings.rerank_candidate_limit or 20
    fused: dict[str, dict[str, Any]] = {}

    for rank, item in enumerate(dense_results or [], start=1):
        chunk_id = str(item["id"])
        entry = dict(item)
        entry["denseRank"] = item.get("denseRank") or rank
        entry["rrfScore"] = 1.0 / (rrf_k + rank)
        fused[chunk_id] = entry

    for rank, item in enumerate(sparse_results or [], start=1):
        chunk_id = str(item["id"])
        score_delta = 1.0 / (rrf_k + rank)
        if chunk_id not in fused:
            entry = dict(item)
            entry["sparseRank"] = item.get("sparseRank") or rank
            entry["rrfScore"] = score_delta
            fused[chunk_id] = entry
        else:
            fused[chunk_id]["sparseRank"] = item.get("sparseRank") or rank
            fused[chunk_id]["bm25Score"] = max(
                float(fused[chunk_id].get("bm25Score") or 0.0),
                float(item.get("bm25Score") or 0.0),
            )
            fused[chunk_id]["rrfScore"] = float(fused[chunk_id]["rrfScore"]) + score_delta

    ranked = sorted(
        fused.values(),
        key=lambda c: (float(c.get("rrfScore") or 0.0), float(c.get("similarity") or 0.0)),
        reverse=True,
    )
    return ranked[:max_candidates]
