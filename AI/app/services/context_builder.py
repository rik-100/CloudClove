import asyncio
import logging
import os
import re
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.services.storage_service import build_page_image_s3_key, download_bytes

logger = logging.getLogger(__name__)


def select_relevant_chunks(
    reranked_candidates: list[dict[str, Any]],
    top_k: int | None = None,
) -> list[dict[str, Any]]:
    """
    Select final chunks with relevance threshold, redundancy filtering,
    cross-modality evidence preservation, and character budget control.
    """
    if not reranked_candidates:
        return []

    settings = get_settings()
    limit = max(1, min(top_k or settings.top_k or 5, settings.max_context_chunks))
    min_score = settings.rerank_min_score
    char_budget = max(2000, settings.max_context_chars)

    has_rerank_scores = any(c.get("rerankScore") is not None for c in reranked_candidates)
    if has_rerank_scores:
        passing = [c for c in reranked_candidates if float(c.get("rerankScore") or 0.0) >= min_score]
        # Keep borderline top candidates only if they have non-trivial score or lexical/vector signal
        if not passing:
            passing = [
                c
                for c in reranked_candidates[:2]
                if float(c.get("rerankScore") or 0.0) >= 0.05
                or float(c.get("similarity") or 0.0) >= 0.45
                or float(c.get("bm25Score") or 0.0) > 0.0
            ]
    else:
        passing = list(reranked_candidates)

    if not passing:
        return []

    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_fingerprints: set[str] = set()
    total_chars = 0

    def _try_add(chunk: dict[str, Any]) -> bool:
        nonlocal total_chars
        cid = str(chunk.get("id") or "")
        if cid and cid in seen_ids:
            return False
        content = str(chunk.get("content") or "").strip()
        if not content:
            return False
        fingerprint = re.sub(r"\s+", " ", content.lower())[:240]
        if fingerprint in seen_fingerprints:
            return False
        if selected and total_chars + len(content) > char_budget:
            return False
        if cid:
            seen_ids.add(cid)
        seen_fingerprints.add(fingerprint)
        selected.append(chunk)
        total_chars += len(content)
        return True

    # Ensure top overall candidates are selected first, while reserving at least 1 slot
    # for the highest-scoring non-text modality (table/chart/image) if present and relevant.
    non_text_best = next(
        (c for c in passing if (c.get("modality") or "text") in ("table", "chart", "image")),
        None,
    )

    reserved_for_visual = 1 if (non_text_best and limit >= 3) else 0
    for chunk in passing:
        if len(selected) >= limit - reserved_for_visual:
            break
        _try_add(chunk)

    if non_text_best and len(selected) < limit:
        _try_add(non_text_best)

    for chunk in passing:
        if len(selected) >= limit:
            break
        _try_add(chunk)

    return selected


async def fetch_page_images_for_chunks(
    selected_chunks: list[dict[str, Any]],
    temp_dir: str,
) -> list[dict[str, Any]]:
    """
    Collect unique (file_id, page_number) references from selected chunks,
    fetch each page image from S3 once, and store to temp_dir (no raw bytes in state).
    """
    if not selected_chunks:
        return []

    settings = get_settings()
    if not settings.is_s3_configured():
        return []

    max_images = max(1, settings.max_page_images)
    # Prioritize pages containing visual/structured modalities first, then page order
    modality_priority = {"chart": 0, "image": 1, "table": 2, "text": 3}

    page_candidates: dict[tuple[str, int], dict[str, Any]] = {}
    for chunk in selected_chunks:
        file_id = str(chunk.get("fileId") or "")
        page_num = int(chunk.get("pageNumber") or 1)
        if not file_id:
            continue
        modality = str(chunk.get("modality") or "text")
        s3_key = chunk.get("s3Key") or build_page_image_s3_key(file_id, page_num)
        key = (file_id, page_num)
        prio = modality_priority.get(modality, 3)

        if key not in page_candidates or prio < page_candidates[key]["priority"]:
            page_candidates[key] = {
                "file_id": file_id,
                "file_name": chunk.get("fileName") or "",
                "page_number": page_num,
                "s3_key": s3_key,
                "priority": prio,
            }

    ordered_pages = sorted(
        page_candidates.values(),
        key=lambda item: (item["priority"], item["file_id"], item["page_number"]),
    )[:max_images]

    out_dir = Path(temp_dir) / "query_pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(4)

    async def _fetch_one(item: dict[str, Any]) -> dict[str, Any] | None:
        async with semaphore:
            img_bytes = await download_bytes(item["s3_key"])
        if not img_bytes:
            return None
        local_path = str(out_dir / f"{item['file_id']}_page_{item['page_number']}.png")
        with open(local_path, "wb") as f:
            f.write(img_bytes)
        return {
            "file_id": item["file_id"],
            "file_name": item["file_name"],
            "page_number": item["page_number"],
            "s3_key": item["s3_key"],
            "local_path": local_path,
        }

    fetched = await asyncio.gather(*(_fetch_one(item) for item in ordered_pages))
    refs = [r for r in fetched if r is not None]
    refs.sort(key=lambda r: (r["file_id"], r["page_number"]))
    return refs


def _format_chunk_for_context(chunk: dict[str, Any], idx: int) -> str:
    modality = str(chunk.get("modality") or "text").lower()
    page_num = int(chunk.get("pageNumber") or 1)
    file_name = chunk.get("fileName") or chunk.get("fileId") or "document"
    meta = chunk.get("metadata") or {}
    content = str(chunk.get("content") or "").strip()

    if modality == "table":
        structured = meta.get("structuredTable")
        label = "STRUCTURED TABLE"
        if isinstance(structured, dict) and structured.get("markdown"):
            body = content
        else:
            body = content
    elif modality == "chart":
        label = "CHART ANALYSIS"
        body = content
    elif modality == "image":
        label = "IMAGE / DIAGRAM DESCRIPTION"
        body = content
    else:
        label = "EXTRACTED TEXT"
        body = content

    return f"[Evidence {idx} | File: {file_name} | Page {page_num} | Modality: {label}]\n{body}"


def build_multimodal_context(
    question: str,
    retrieval_query: str,
    selected_chunks: list[dict[str, Any]],
    page_image_refs: list[dict[str, Any]],
    history: list[dict[str, str]] | None = None,
    file_name: str = "",
) -> dict[str, Any]:
    """
    Construct the multimodal context payload grouped by page number, preserving
    modality distinctions and enforcing token/character budgets.
    """
    settings = get_settings()
    char_budget = max(2000, settings.max_context_chars)

    # Group selected chunks by (file_id, page_number) while maintaining clarity
    grouped_chunks = sorted(
        selected_chunks or [],
        key=lambda c: (str(c.get("fileId") or ""), int(c.get("pageNumber") or 1), int(c.get("chunkIndex") or 0)),
    )

    evidence_blocks: list[str] = []
    used_chars = 0
    for idx, chunk in enumerate(grouped_chunks, start=1):
        block = _format_chunk_for_context(chunk, idx)
        if evidence_blocks and used_chars + len(block) > char_budget:
            break
        evidence_blocks.append(block)
        used_chars += len(block)

    if evidence_blocks:
        context_text = "\n\n---\n\n".join(evidence_blocks)
    else:
        context_text = "No relevant evidence was retrieved from the indexed document(s)."

    recent_history = [
        m for m in (history or [])[-6:] if m.get("content") and m.get("role") in ("user", "assistant")
    ]
    history_text = ""
    if recent_history:
        lines = [
            f"{'Assistant' if m['role'] == 'assistant' else 'User'}: {m['content'][:1000]}"
            for m in recent_history
        ]
        history_text = "\nCONVERSATION HISTORY:\n" + "\n".join(lines) + "\n"

    attached_pages = [
        f"{ref.get('file_name') or ref['file_id']} Page {ref['page_number']}"
        for ref in (page_image_refs or [])
        if ref.get("local_path") and os.path.exists(ref["local_path"])
    ]
    visual_notice = (
        "\nATTACHED PDF PAGE IMAGES:\n"
        + "\n".join(f"- Image {i}: {label}" for i, label in enumerate(attached_pages, start=1))
        + "\nInspect these rendered PDF pages directly alongside the extracted text, tables, charts, and diagrams.\n"
        if attached_pages
        else ""
    )

    doc_notice = f' for "{file_name}"' if file_name else ""
    query_note = (
        f"\nRESOLVED SEARCH INTENT: {retrieval_query}\n"
        if retrieval_query and retrieval_query.strip() != question.strip()
        else ""
    )

    prompt = f"""You are Drivea's accurate, evidence-grounded multimodal document assistant{doc_notice}.

INSTRUCTIONS:
1. Answer ONLY using the retrieved document evidence (extracted text, structured tables, chart analyses, image descriptions) and the attached PDF page images.
2. When tables and charts contain relevant figures, inspect and compare them carefully.
3. NEVER fabricate missing numbers or assume facts absent from the document.
4. Distinguish clearly between exact extracted facts and approximate visual readings when chart values are not explicitly labeled.
5. If the retrieved evidence and attached page images do not contain enough information to answer the question, state clearly: "I could not find enough information in the document to answer that."
6. Include inline PDF page citations like [Page 3] or [Pages 2, 5] ONLY for pages present in the retrieved evidence.
7. Format as clean, readable plain text without Markdown symbols (*, #, **, bullet dashes). Start directly with the answer without filler preambles like "Based on the provided document...".
{history_text}{visual_notice}{query_note}
RETRIEVED MULTIMODAL EVIDENCE:
==================================================
{context_text}
==================================================

USER QUESTION:
{question}

ANSWER:"""

    return {
        "prompt": prompt,
        "attached_page_count": len(attached_pages),
        "evidence_count": len(evidence_blocks),
        "context_chars": used_chars,
    }
