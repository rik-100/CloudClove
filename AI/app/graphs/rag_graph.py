import logging
import os
import uuid
from typing import Any

from google.genai import types
from langgraph.graph import END, START, StateGraph

from app.config import get_settings
from app.schemas.rag_state import RagState
from app.services.citation_service import validate_and_format_citations
from app.services.context_builder import (
    build_multimodal_context,
    fetch_page_images_for_chunks,
    select_relevant_chunks,
)
from app.services.embedding_service import generate_query_embedding
from app.services.gemini_client import generate_content_with_retry
from app.services.query_preparer import prepare_retrieval_query
from app.services.reranker import rerank_candidates
from app.services.retrieval import (
    dense_retrieve,
    reciprocal_rank_fusion,
    sparse_retrieve,
    verify_retrieval_scope,
)
from app.services.storage_service import cleanup_temp_dir, create_run_temp_dir

logger = logging.getLogger(__name__)


async def verify_scope_node(state: RagState) -> RagState:
    """Node 1: Validate file/folder/owner authorization and confirm indexed state."""
    verified = await verify_retrieval_scope(
        file_id=state.get("file_id"),
        folder_id=state.get("folder_id"),
        owner_id=state.get("owner_id"),
    )
    return {
        "scope_verified": True,
        "file_id": verified["file_id"],
        "folder_id": verified["folder_id"],
        "owner_id": verified["owner_id"],
        "resolved_file_names": verified.get("resolved_file_names") or {},
    }


async def prepare_query_node(state: RagState) -> RagState:
    """Node 2: Normalize question and resolve conversational follow-ups into a standalone query."""
    retrieval_query, was_rewritten = await prepare_retrieval_query(
        question=state["question"],
        history=state.get("history") or [],
    )
    return {
        "question": state["question"].strip(),
        "retrieval_query": retrieval_query,
        "query_rewritten": was_rewritten,
    }


async def embed_query_node(state: RagState) -> RagState:
    """Node 3: Generate and validate embedding for the contextualized retrieval query."""
    query_text = state.get("retrieval_query") or state["question"]
    embedding = await generate_query_embedding(query_text)
    return {"query_embedding": embedding}


async def dense_retrieve_node(state: RagState) -> RagState:
    """Node 4 (Parallel Branch A): Semantic cosine retrieval via pgvector."""
    try:
        rows = await dense_retrieve(
            query_embedding=state["query_embedding"],
            file_id=state.get("file_id"),
            folder_id=state.get("folder_id"),
            owner_id=state.get("owner_id"),
        )
        return {"dense_results": rows}
    except Exception as err:
        logger.warning(f"[RagGraph:dense_retrieve] Error: {err}")
        return {"dense_results": [], "retrieval_errors": [f"dense_retrieve: {err}"]}


async def sparse_retrieve_node(state: RagState) -> RagState:
    """Node 5 (Parallel Branch B): Lexical Full-Text Search via PostgreSQL tsvector."""
    try:
        query_text = state.get("retrieval_query") or state["question"]
        rows = await sparse_retrieve(
            query_text=query_text,
            file_id=state.get("file_id"),
            folder_id=state.get("folder_id"),
            owner_id=state.get("owner_id"),
        )
        return {"sparse_results": rows}
    except Exception as err:
        logger.warning(f"[RagGraph:sparse_retrieve] Error: {err}")
        return {"sparse_results": [], "retrieval_errors": [f"sparse_retrieve: {err}"]}


async def rrf_fusion_node(state: RagState) -> RagState:
    """Node 6: Combine dense and sparse rankings via Reciprocal Rank Fusion."""
    dense_rows = state.get("dense_results") or []
    sparse_rows = state.get("sparse_results") or []

    if not dense_rows and not sparse_rows and state.get("retrieval_errors"):
        raise RuntimeError("Both dense and sparse retrieval failed: " + "; ".join(state["retrieval_errors"]))

    fused = reciprocal_rank_fusion(dense_results=dense_rows, sparse_results=sparse_rows)
    return {"fused_candidates": fused}


async def rerank_node(state: RagState) -> RagState:
    """Node 7: Rerank fused candidates with Gemini."""
    reranked = await rerank_candidates(
        question=state["question"],
        retrieval_query=state.get("retrieval_query"),
        candidates=state.get("fused_candidates") or [],
    )
    return {"reranked_candidates": reranked}


async def select_relevant_chunks_node(state: RagState) -> RagState:
    """Node 8: Filter and select diverse, budgeted evidence chunks."""
    selected = select_relevant_chunks(
        reranked_candidates=state.get("reranked_candidates") or [],
        top_k=state.get("top_k"),
    )
    return {"selected_chunks": selected}


async def fetch_page_images_node(state: RagState) -> RagState:
    """Node 9: Fetch deduplicated original rendered PDF page images from S3 onto temp disk."""
    temp_dir = state.get("temp_dir") or create_run_temp_dir("drivea_rag_")
    refs = await fetch_page_images_for_chunks(
        selected_chunks=state.get("selected_chunks") or [],
        temp_dir=temp_dir,
    )
    return {"temp_dir": temp_dir, "page_image_refs": refs}


async def build_multimodal_context_node(state: RagState) -> RagState:
    """Node 10: Construct structured multimodal context grouped by page and modality."""
    file_name = state.get("file_name") or ""
    if not file_name and state.get("file_id"):
        file_name = (state.get("resolved_file_names") or {}).get(state["file_id"], "")

    bundle = build_multimodal_context(
        question=state["question"],
        retrieval_query=state.get("retrieval_query") or state["question"],
        selected_chunks=state.get("selected_chunks") or [],
        page_image_refs=state.get("page_image_refs") or [],
        history=state.get("history") or [],
        file_name=file_name,
    )
    return {"context_bundle": bundle}


async def generate_answer_node(state: RagState) -> RagState:
    """Node 11: Generate grounded multimodal answer with Gemini and configured fallback."""
    selected_chunks = state.get("selected_chunks") or []
    if not selected_chunks:
        return {
            "raw_answer": "I could not find enough information in the document to answer that."
        }

    settings = get_settings()
    primary_model = settings.llm_model or "gemini-3.8-flash"
    fallback_models = ["gemini-flash-latest"] if primary_model != "gemini-flash-latest" else []

    contents: list[Any] = []
    for ref in state.get("page_image_refs") or []:
        local_path = ref.get("local_path")
        if local_path and os.path.exists(local_path):
            with open(local_path, "rb") as f:
                contents.append(types.Part.from_bytes(data=f.read(), mime_type="image/png"))

    prompt = (state.get("context_bundle") or {}).get("prompt") or state["question"]
    contents.append(prompt)

    response = await generate_content_with_retry(
        model_name=primary_model,
        contents=contents,
        config=types.GenerateContentConfig(
            temperature=0.2,
            top_p=0.95,
            max_output_tokens=2048,
        ),
        operation="rag_generate_answer",
        fallback_models=fallback_models,
    )
    return {"raw_answer": (response.text or "").strip()}


async def validate_and_format_citations_node(state: RagState) -> RagState:
    """Node 12: Validate citations against retrieved chunks and build final API response."""
    selected_chunks = state.get("selected_chunks") or []
    formatted = validate_and_format_citations(
        raw_answer=state.get("raw_answer") or "",
        selected_chunks=selected_chunks,
    )

    chunk_previews = [
        {
            "chunkId": str(c.get("id") or ""),
            "chunkIndex": int(c.get("chunkIndex") or 0),
            "pageNumber": int(c.get("pageNumber") or 1),
            "modality": str(c.get("modality") or "text"),
            "similarity": round(float(c.get("similarity") or 0.0), 4),
            "rerankScore": (
                round(float(c["rerankScore"]), 4) if c.get("rerankScore") is not None else None
            ),
            "rrfScore": (
                round(float(c["rrfScore"]), 6) if c.get("rrfScore") is not None else None
            ),
            "s3Key": c.get("s3Key"),
            "contentPreview": c["content"][:150] + ("..." if len(c["content"]) > 150 else ""),
            "fileId": c.get("fileId"),
            "fileName": c.get("fileName"),
        }
        for c in selected_chunks
    ]

    result = {
        "success": True,
        "answer": formatted["answer"],
        "citations": formatted["citations"],
        "detailedCitations": formatted["detailedCitations"],
        "chunks": chunk_previews,
        "fileId": state.get("file_id"),
        "retrievalQuery": state.get("retrieval_query"),
    }

    return {
        "answer": formatted["answer"],
        "citations": formatted["citations"],
        "detailed_citations": formatted["detailedCitations"],
        "result": result,
    }


def build_rag_graph():
    builder = StateGraph(RagState)

    builder.add_node("verify_scope", verify_scope_node)
    builder.add_node("prepare_query", prepare_query_node)
    builder.add_node("embed_query", embed_query_node)
    builder.add_node("dense_retrieve", dense_retrieve_node)
    builder.add_node("sparse_retrieve", sparse_retrieve_node)
    builder.add_node("rrf_fusion", rrf_fusion_node)
    builder.add_node("rerank", rerank_node)
    builder.add_node("select_relevant_chunks", select_relevant_chunks_node)
    builder.add_node("fetch_page_images", fetch_page_images_node)
    builder.add_node("build_multimodal_context", build_multimodal_context_node)
    builder.add_node("generate_answer", generate_answer_node)
    builder.add_node("validate_and_format_citations", validate_and_format_citations_node)

    builder.add_edge(START, "verify_scope")
    builder.add_edge("verify_scope", "prepare_query")
    builder.add_edge("prepare_query", "embed_query")

    # Parallel hybrid retrieval fan-out and fan-in
    builder.add_edge("embed_query", "dense_retrieve")
    builder.add_edge("embed_query", "sparse_retrieve")
    builder.add_edge("dense_retrieve", "rrf_fusion")
    builder.add_edge("sparse_retrieve", "rrf_fusion")

    builder.add_edge("rrf_fusion", "rerank")
    builder.add_edge("rerank", "select_relevant_chunks")
    builder.add_edge("select_relevant_chunks", "fetch_page_images")
    builder.add_edge("fetch_page_images", "build_multimodal_context")
    builder.add_edge("build_multimodal_context", "generate_answer")
    builder.add_edge("generate_answer", "validate_and_format_citations")
    builder.add_edge("validate_and_format_citations", END)

    return builder.compile()


rag_graph = build_rag_graph()


async def run_query_pipeline(
    question: str,
    file_id: str | None = None,
    folder_id: str | None = None,
    owner_id: str | None = None,
    history: list[dict[str, str]] | None = None,
    file_name: str = "",
    top_k: int | None = None,
) -> dict[str, Any]:
    if not question or not question.strip():
        raise ValueError("A valid question string is required")

    temp_dir = create_run_temp_dir("drivea_rag_")
    run_id = uuid.uuid4().hex
    try:
        final_state = await rag_graph.ainvoke(
            {
                "run_id": run_id,
                "file_id": file_id,
                "folder_id": folder_id,
                "owner_id": owner_id,
                "question": question.strip(),
                "history": history or [],
                "file_name": file_name,
                "top_k": top_k,
                "temp_dir": temp_dir,
                "retrieval_errors": [],
            }
        )
        return final_state["result"]
    finally:
        cleanup_temp_dir(temp_dir)
