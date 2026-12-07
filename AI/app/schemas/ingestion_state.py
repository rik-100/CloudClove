import operator
from typing import Annotated, Any, TypedDict


class IngestionState(TypedDict, total=False):
    """LangGraph State for the Multimodal Document Ingestion Graph."""

    run_id: str
    file_id: str
    file_name: str
    file_url: str
    force_reindex: bool

    # Index check
    is_indexed: bool
    existing_chunk_count: int
    existing_status: str | None
    already_indexed: bool

    # Temp storage & parsed PDF metadata (no binary payloads in state)
    temp_dir: str
    pdf_path: str
    num_pages: int
    doc_title: str | None
    pages: list[dict[str, Any]]
    uploaded_s3_keys: list[str]

    # Parallel extraction outputs combined with reducers
    extraction_results: Annotated[list[dict[str, Any]], operator.add]
    extraction_errors: Annotated[list[dict[str, Any]], operator.add]

    # Normalization, embedding & persistence
    merged_extractions: list[dict[str, Any]]
    chunks: list[dict[str, Any]]
    modality_counts: dict[str, int]
    embeddings: list[list[float]]
    stored_chunk_count: int
    index_status: str
    error_message: str | None
    result: dict[str, Any]


class ExtractionTaskState(TypedDict, total=False):
    """Payload sent via LangGraph Send API to parallel extraction branches."""

    file_id: str
    file_name: str
    doc_title: str | None
    num_pages: int
    pages: list[dict[str, Any]]
    pdf_path: str | None
    branch_modality: str
