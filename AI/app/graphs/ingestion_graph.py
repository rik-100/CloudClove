import json
import logging
import os
import uuid
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pgvector import Vector

from app.config import get_settings
from app.db import get_pool
from app.extractors.chart_analyzer import analyze_charts_on_pages
from app.extractors.image_analyzer import analyze_images_on_pages
from app.extractors.pdf_parser import (
    download_pdf_to_file,
    parse_pdf_structure,
    render_and_upload_pages,
)
from app.extractors.table_extractor import extract_tables_from_pages
from app.extractors.text_extractor import extract_text_from_pages
from app.schemas.ingestion_state import ExtractionTaskState, IngestionState
from app.services.document_normalizer import (
    merge_and_sort_extractions,
    normalize_and_validate_chunks,
)
from app.services.embedding_service import generate_chunk_embeddings
from app.services.index_status_service import (
    get_document_indexing_status,
    is_processing_stale,
    upsert_index_status,
    validate_uuid,
)
from app.services.storage_service import (
    cleanup_obsolete_file_assets,
    cleanup_temp_dir,
    create_run_temp_dir,
)

logger = logging.getLogger(__name__)


async def check_index_node(state: IngestionState) -> IngestionState:
    """Node 1: Verify existing index status, prevent duplicate ingestion, and handle forceReindex."""
    file_id = state["file_id"]
    force_reindex = bool(state.get("force_reindex", False))
    status_info = await get_document_indexing_status(file_id)

    is_indexed = bool(status_info["isIndexed"])
    chunk_count = int(status_info["chunkCount"])
    current_status = status_info.get("status", "pending")

    if current_status == "processing" and not force_reindex and not is_processing_stale(status_info.get("updatedAt")):
        raise ValueError("Document ingestion is already in progress. Please wait and retry shortly.")

    if is_indexed and not force_reindex:
        return {
            "is_indexed": True,
            "existing_chunk_count": chunk_count,
            "existing_status": current_status,
            "already_indexed": True,
            "index_status": "completed",
            "result": {
                "success": True,
                "alreadyIndexed": True,
                "status": "completed",
                "message": f"Document is already indexed ({chunk_count} chunks).",
                "fileId": file_id,
                "fileName": state.get("file_name", ""),
                "chunkCount": chunk_count,
                "numPages": status_info.get("numPages"),
                "modalityCounts": status_info.get("modalityCounts") or {},
                "extractionErrors": [],
            },
        }

    # Mark status as processing (preserving existing chunks until atomic DB replacement succeeds)
    await upsert_index_status(
        file_id=file_id,
        status="processing",
        chunk_count=chunk_count,
        error_message=None,
        mark_started=True,
    )

    return {
        "is_indexed": is_indexed,
        "existing_chunk_count": chunk_count,
        "existing_status": current_status,
        "already_indexed": False,
        "index_status": "processing",
    }


def route_after_check(state: IngestionState) -> str:
    if state.get("already_indexed"):
        return END
    return "download_and_parse_pdf"


async def download_and_parse_pdf_node(state: IngestionState) -> IngestionState:
    """Node 2: Download PDF to temp file, validate PDF structure, and extract layout metadata."""
    temp_dir = state.get("temp_dir") or create_run_temp_dir("drivea_ingest_")
    pdf_path = os.path.join(temp_dir, f"{state['file_id']}.pdf")

    await download_pdf_to_file(state["file_url"], pdf_path)
    parsed = parse_pdf_structure(pdf_path)

    logger.info(
        f"[IngestionGraph] Parsed PDF {state.get('file_name') or state['file_id']} "
        f"({parsed['num_pages']} pages)"
    )

    return {
        "temp_dir": temp_dir,
        "pdf_path": pdf_path,
        "num_pages": parsed["num_pages"],
        "doc_title": parsed["doc_title"],
        "pages": parsed["pages"],
    }


async def render_pages_and_detect_content_node(state: IngestionState) -> IngestionState:
    """Node 3: Render PDF pages to PNGs on disk, upload to S3, and attach S3 keys & paths."""
    pages = state.get("pages") or []
    temp_dir = state["temp_dir"]
    pdf_path = state["pdf_path"]
    file_id = state["file_id"]

    updated_pages, uploaded_keys = await render_and_upload_pages(
        file_id=file_id,
        pdf_path=pdf_path,
        pages=pages,
        temp_dir=temp_dir,
    )

    logger.info(
        f"[IngestionGraph] Rendered {len(updated_pages)} page(s); uploaded {len(uploaded_keys)} S3 image(s)."
    )

    return {
        "pages": updated_pages,
        "uploaded_s3_keys": uploaded_keys,
    }


def _batch_pages(pages: list[dict[str, Any]], batch_size: int) -> list[list[dict[str, Any]]]:
    size = max(1, batch_size)
    return [pages[i : i + size] for i in range(0, len(pages), size)]


def dispatch_extraction_tasks(state: IngestionState) -> list[Send] | str:
    """Dynamic LangGraph Send fan-out to bounded parallel modality extraction branches."""
    settings = get_settings()
    pages = state.get("pages") or []
    batch_size = settings.ingestion_page_batch_size

    common = {
        "file_id": state["file_id"],
        "file_name": state.get("file_name") or state["file_id"],
        "doc_title": state.get("doc_title"),
        "num_pages": state.get("num_pages") or len(pages),
        "pdf_path": state.get("pdf_path"),
    }

    sends: list[Send] = []

    text_pages = [p for p in pages if p.get("has_text")]
    for batch in _batch_pages(text_pages, batch_size):
        sends.append(Send("extract_text", ExtractionTaskState(**common, pages=batch, branch_modality="text")))

    table_pages = [p for p in pages if p.get("has_tables")]
    for batch in _batch_pages(table_pages, batch_size):
        sends.append(Send("extract_tables", ExtractionTaskState(**common, pages=batch, branch_modality="table")))

    if settings.enable_vision_analysis:
        chart_pages = [p for p in pages if p.get("has_charts")]
        for batch in _batch_pages(chart_pages, batch_size):
            sends.append(Send("analyze_charts", ExtractionTaskState(**common, pages=batch, branch_modality="chart")))

        image_pages = [p for p in pages if p.get("has_images")]
        for batch in _batch_pages(image_pages, batch_size):
            sends.append(Send("analyze_images", ExtractionTaskState(**common, pages=batch, branch_modality="image")))

    if not sends:
        return "merge_extraction_results"
    return sends


async def extract_text_node(state: ExtractionTaskState) -> dict[str, Any]:
    """Node 4 (Parallel Branch A): Extract reading-order text and OCR fallback chunks."""
    items, errors = await extract_text_from_pages(
        file_id=state["file_id"],
        file_name=state.get("file_name", ""),
        doc_title=state.get("doc_title"),
        num_pages=int(state.get("num_pages") or 1),
        pages=state.get("pages") or [],
    )
    return {"extraction_results": items, "extraction_errors": errors}


async def extract_tables_node(state: ExtractionTaskState) -> dict[str, Any]:
    """Node 5 (Parallel Branch B): Extract structured tables with Vision fallback."""
    items, errors = await extract_tables_from_pages(
        file_id=state["file_id"],
        file_name=state.get("file_name", ""),
        doc_title=state.get("doc_title"),
        num_pages=int(state.get("num_pages") or 1),
        pdf_path=state.get("pdf_path") or "",
        pages=state.get("pages") or [],
    )
    return {"extraction_results": items, "extraction_errors": errors}


async def analyze_charts_node(state: ExtractionTaskState) -> dict[str, Any]:
    """Node 6 (Parallel Branch C): Analyze charts and graphs using Gemini Vision."""
    items, errors = await analyze_charts_on_pages(
        file_id=state["file_id"],
        file_name=state.get("file_name", ""),
        doc_title=state.get("doc_title"),
        num_pages=int(state.get("num_pages") or 1),
        pages=state.get("pages") or [],
    )
    return {"extraction_results": items, "extraction_errors": errors}


async def analyze_images_node(state: ExtractionTaskState) -> dict[str, Any]:
    """Node 7 (Parallel Branch D): Analyze meaningful images and diagrams using Gemini Vision."""
    items, errors = await analyze_images_on_pages(
        file_id=state["file_id"],
        file_name=state.get("file_name", ""),
        doc_title=state.get("doc_title"),
        num_pages=int(state.get("num_pages") or 1),
        pages=state.get("pages") or [],
    )
    return {"extraction_results": items, "extraction_errors": errors}


async def merge_extraction_results_node(state: IngestionState) -> IngestionState:
    """Node 8: Combine results from all parallel extraction branches."""
    raw_results = state.get("extraction_results") or []
    merged = merge_and_sort_extractions(raw_results)
    errors = state.get("extraction_errors") or []

    logger.info(
        f"[IngestionGraph] Merged {len(merged)} extraction item(s) "
        f"with {len(errors)} non-fatal branch error(s)."
    )
    return {"merged_extractions": merged}


async def normalize_and_validate_chunks_node(state: IngestionState) -> IngestionState:
    """Node 9: Normalize all modalities into unified independently searchable chunks."""
    chunks, modality_counts = normalize_and_validate_chunks(
        file_id=state["file_id"],
        merged_extractions=state.get("merged_extractions") or [],
        file_name=state.get("file_name") or "",
        doc_title=state.get("doc_title"),
        num_pages=state.get("num_pages"),
    )

    if not chunks:
        raise ValueError("No extractable text, tables, charts, or visual content found in PDF.")

    return {
        "chunks": chunks,
        "modality_counts": modality_counts,
    }


async def generate_embeddings_node(state: IngestionState) -> IngestionState:
    """Node 10: Batch-generate textual embeddings for every normalized chunk."""
    chunks = state.get("chunks") or []
    embeddings = await generate_chunk_embeddings(chunks)
    if len(embeddings) != len(chunks):
        raise RuntimeError(
            f"Embedding count mismatch: expected {len(chunks)}, got {len(embeddings)}."
        )
    return {"embeddings": embeddings}


async def store_document_chunks_node(state: IngestionState) -> IngestionState:
    """
    Node 11: Atomically replace document chunks in PostgreSQL/pgvector inside a transaction,
    and clean up any obsolete S3 page assets only after the database commit succeeds.
    """
    file_id = state["file_id"]
    chunks = state.get("chunks") or []
    embeddings = state.get("embeddings") or []

    pool = get_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM document_chunks WHERE file_id = %s", (file_id,))
                rows = [
                    (
                        chunk["id"],
                        file_id,
                        chunk["chunk_index"],
                        chunk["page_number"],
                        chunk["modality"],
                        chunk["content"],
                        chunk.get("s3_key"),
                        Vector(emb),
                        json.dumps(chunk.get("metadata") or {}),
                    )
                    for chunk, emb in zip(chunks, embeddings)
                ]
                await cur.executemany(
                    """
                    INSERT INTO document_chunks (
                        id,
                        file_id,
                        chunk_index,
                        page_number,
                        modality,
                        content,
                        s3_key,
                        embedding,
                        metadata
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    rows,
                )

    # Only after DB commit succeeds, remove obsolete S3 objects from earlier indexing versions
    keep_keys = set(state.get("uploaded_s3_keys") or [])
    for chunk in chunks:
        if chunk.get("s3_key"):
            keep_keys.add(chunk["s3_key"])
    await cleanup_obsolete_file_assets(file_id=file_id, keep_keys=keep_keys)

    logger.info(f"[IngestionGraph] Stored {len(chunks)} multimodal chunks for file {file_id}.")
    return {"stored_chunk_count": len(chunks)}


async def update_index_status_node(state: IngestionState) -> IngestionState:
    """Node 12: Mark document ingestion as completed and return structured summary."""
    file_id = state["file_id"]
    file_name = state.get("file_name", "")
    num_pages = state.get("num_pages")
    chunk_count = int(state.get("stored_chunk_count") or len(state.get("chunks") or []))
    modality_counts = state.get("modality_counts") or {}
    extraction_errors = state.get("extraction_errors") or []

    await upsert_index_status(
        file_id=file_id,
        status="completed",
        num_pages=num_pages,
        chunk_count=chunk_count,
        modality_counts=modality_counts,
        extraction_errors=extraction_errors,
        error_message=None,
        mark_completed=True,
    )

    return {
        "index_status": "completed",
        "result": {
            "success": True,
            "alreadyIndexed": False,
            "status": "completed",
            "message": f"Multimodal document ingestion completed ({chunk_count} units indexed).",
            "fileId": file_id,
            "fileName": file_name,
            "chunkCount": chunk_count,
            "numPages": num_pages,
            "modalityCounts": modality_counts,
            "extractionErrors": extraction_errors,
        },
    }


def build_ingestion_graph():
    builder = StateGraph(IngestionState)

    builder.add_node("check_index", check_index_node)
    builder.add_node("download_and_parse_pdf", download_and_parse_pdf_node)
    builder.add_node("render_pages_and_detect_content", render_pages_and_detect_content_node)
    builder.add_node("extract_text", extract_text_node)
    builder.add_node("extract_tables", extract_tables_node)
    builder.add_node("analyze_charts", analyze_charts_node)
    builder.add_node("analyze_images", analyze_images_node)
    builder.add_node("merge_extraction_results", merge_extraction_results_node)
    builder.add_node("normalize_and_validate_chunks", normalize_and_validate_chunks_node)
    builder.add_node("generate_embeddings", generate_embeddings_node)
    builder.add_node("store_document_chunks", store_document_chunks_node)
    builder.add_node("update_index_status", update_index_status_node)

    builder.add_edge(START, "check_index")
    builder.add_conditional_edges(
        "check_index",
        route_after_check,
        {
            "download_and_parse_pdf": "download_and_parse_pdf",
            END: END,
        },
    )
    builder.add_edge("download_and_parse_pdf", "render_pages_and_detect_content")
    builder.add_conditional_edges(
        "render_pages_and_detect_content",
        dispatch_extraction_tasks,
        [
            "extract_text",
            "extract_tables",
            "analyze_charts",
            "analyze_images",
            "merge_extraction_results",
        ],
    )
    builder.add_edge("extract_text", "merge_extraction_results")
    builder.add_edge("extract_tables", "merge_extraction_results")
    builder.add_edge("analyze_charts", "merge_extraction_results")
    builder.add_edge("analyze_images", "merge_extraction_results")
    builder.add_edge("merge_extraction_results", "normalize_and_validate_chunks")
    builder.add_edge("normalize_and_validate_chunks", "generate_embeddings")
    builder.add_edge("generate_embeddings", "store_document_chunks")
    builder.add_edge("store_document_chunks", "update_index_status")
    builder.add_edge("update_index_status", END)

    return builder.compile()


ingestion_graph = build_ingestion_graph()


async def run_ingestion_pipeline(
    file_id: str,
    file_name: str = "",
    file_url: str = "",
    force_reindex: bool = False,
) -> dict[str, Any]:
    validated_file_id = validate_uuid(file_id, "fileId")
    if not validated_file_id:
        raise ValueError("fileId is required for document ingestion")
    if not file_url or not file_url.strip():
        raise ValueError("fileUrl must be provided for ingestion")

    temp_dir = create_run_temp_dir("drivea_ingest_")
    run_id = uuid.uuid4().hex
    try:
        final_state = await ingestion_graph.ainvoke(
            {
                "run_id": run_id,
                "file_id": validated_file_id,
                "file_name": file_name,
                "file_url": file_url.strip(),
                "force_reindex": force_reindex,
                "temp_dir": temp_dir,
                "extraction_results": [],
                "extraction_errors": [],
            }
        )
        return final_state["result"]
    except Exception as err:
        # Record failure without corrupting or disabling a previously valid index
        try:
            existing = await get_document_indexing_status(validated_file_id)
            prev_chunks = int(existing.get("chunkCount") or 0)
            preserve_completed = prev_chunks > 0
            await upsert_index_status(
                file_id=validated_file_id,
                status="completed" if preserve_completed else "failed",
                chunk_count=prev_chunks,
                error_message=(
                    f"Reindex attempt failed (previous index preserved): {err}"
                    if preserve_completed
                    else str(err)
                )[:1000],
            )
        except Exception as status_err:
            logger.warning(f"[IngestionGraph] Failed to record error status: {status_err}")
        raise
    finally:
        cleanup_temp_dir(temp_dir)
