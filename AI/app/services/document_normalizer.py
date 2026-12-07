import re
import uuid
from typing import Any

from app.schemas.document import Modality, NormalizedChunk

VALID_MODALITIES: tuple[Modality, ...] = ("text", "table", "chart", "image")
MODALITY_SORT_ORDER: dict[str, int] = {"text": 0, "table": 1, "chart": 2, "image": 3}


def _is_meaningful_content(content: str) -> bool:
    stripped = (content or "").strip()
    if len(stripped) < 3:
        return False
    # Reject chunks that contain only punctuation or whitespace
    if not re.search(r"[A-Za-z0-9]", stripped):
        return False
    return True


def build_stable_chunk_id(file_id: str, page_number: int, modality: str, chunk_index: int) -> str:
    """Generate a deterministic UUIDv5 identifier for a document chunk."""
    seed = f"drivea:{file_id}:p{page_number}:{modality}:idx{chunk_index}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, seed))


def merge_and_sort_extractions(extraction_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order extracted items deterministically by page number and modality."""
    indexed = list(enumerate(extraction_results or []))
    indexed.sort(
        key=lambda pair: (
            int(pair[1].get("page_number") or 1),
            MODALITY_SORT_ORDER.get(str(pair[1].get("modality") or "text"), 99),
            pair[0],
        )
    )
    return [item for _, item in indexed]


def normalize_and_validate_chunks(
    file_id: str,
    merged_extractions: list[dict[str, Any]],
    file_name: str = "",
    doc_title: str | None = None,
    num_pages: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Normalize all extracted modality items into one unified searchable chunk schema.
    No parent-child hierarchies are created; every chunk is independently searchable.
    """
    normalized: list[dict[str, Any]] = []
    modality_counts: dict[str, int] = {"text": 0, "table": 0, "chart": 0, "image": 0}
    seen_dedupe_keys: set[tuple[int, str, str]] = set()

    for item in merged_extractions or []:
        modality = str(item.get("modality") or "").strip().lower()
        if modality not in VALID_MODALITIES:
            continue

        content = str(item.get("content") or "").strip()
        if not _is_meaningful_content(content):
            continue

        page_number = max(1, int(item.get("page_number") or 1))
        dedupe_key = (page_number, modality, re.sub(r"\s+", " ", content.lower()))
        if dedupe_key in seen_dedupe_keys:
            continue
        seen_dedupe_keys.add(dedupe_key)

        chunk_index = len(normalized)
        chunk_id = build_stable_chunk_id(file_id, page_number, modality, chunk_index)

        raw_meta = dict(item.get("metadata") or {})
        s3_key = item.get("s3_key") or raw_meta.get("s3Key") or None
        bbox = item.get("bbox") or raw_meta.get("bbox")

        metadata: dict[str, Any] = {
            **raw_meta,
            "chunkId": chunk_id,
            "fileId": file_id,
            "fileName": raw_meta.get("fileName") or file_name,
            "title": raw_meta.get("title") or doc_title,
            "numPages": raw_meta.get("numPages") or num_pages,
            "pageNumber": page_number,
            "modality": modality,
            "s3Key": s3_key,
            "charCount": len(content),
        }
        if bbox is not None:
            metadata["bbox"] = bbox
        if item.get("extraction_source"):
            metadata["extractionSource"] = item["extraction_source"]
        if item.get("section_heading"):
            metadata["sectionHeading"] = item["section_heading"]

        validated = NormalizedChunk(
            id=chunk_id,
            file_id=file_id,
            chunk_index=chunk_index,
            page_number=page_number,
            modality=modality,  # type: ignore[arg-type]
            content=content,
            metadata=metadata,
            s3_key=s3_key,
        )
        normalized.append(validated.model_dump())
        modality_counts[modality] += 1

    return normalized, modality_counts
