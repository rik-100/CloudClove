import operator
from typing import Annotated, Any, TypedDict


class RagState(TypedDict, total=False):
    """LangGraph State for the Multimodal RAG Query Graph."""

    run_id: str
    file_id: str | None
    folder_id: str | None
    owner_id: str | None
    question: str
    history: list[dict[str, str]]
    file_name: str
    top_k: int | None

    # Scope verification & query preparation
    scope_verified: bool
    resolved_file_names: dict[str, str]
    retrieval_query: str
    query_rewritten: bool
    query_embedding: list[float]

    # Parallel hybrid retrieval outputs
    dense_results: list[dict[str, Any]]
    sparse_results: list[dict[str, Any]]
    retrieval_errors: Annotated[list[str], operator.add]

    # Fusion, reranking & selection
    fused_candidates: list[dict[str, Any]]
    reranked_candidates: list[dict[str, Any]]
    selected_chunks: list[dict[str, Any]]

    # Visual assets referenced by path/S3 key (no raw bytes in state)
    temp_dir: str
    page_image_refs: list[dict[str, Any]]

    # Context construction, generation & citation validation
    context_bundle: dict[str, Any]
    raw_answer: str
    answer: str
    citations: list[int]
    detailed_citations: list[dict[str, Any]]
    result: dict[str, Any]
