import re
from typing import Any


def clean_plain_text_response(text: str) -> str:
    """Clean unintended Markdown symbols and filler boilerplate while preserving inline page citations."""
    if not text or not isinstance(text, str):
        return ""

    cleaned = text.strip()
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"^[ \t]*[*\-+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = cleaned.replace("*", "")
    cleaned = re.sub(
        r"^(Based on the (provided )?(document|context|excerpts),?\s*|According to the (provided )?(document|context|excerpts),?\s*|In the (provided )?document,?\s*)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )

    if "```" not in cleaned:
        cleaned = cleaned.replace("`", "")

    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _extract_cited_page_numbers(answer_text: str) -> list[int]:
    """Extract page numbers referenced in [Page N], [Pages N, M], or Page N patterns."""
    pages: list[int] = []
    # Match bracketed groups like [Page 3] or [Pages 2, 5, 7]
    for group in re.findall(r"\[Pages?\s+([0-9,\s]+)\]", answer_text, flags=re.IGNORECASE):
        for num in re.findall(r"\d+", group):
            pages.append(int(num))
    # Also match standalone "Page N" references
    for num in re.findall(r"\bPage\s+(\d+)\b", answer_text, flags=re.IGNORECASE):
        pages.append(int(num))
    return pages


def _strip_invalid_page_citations(answer_text: str, valid_pages: set[int]) -> str:
    """Remove unsupported page numbers from bracketed citations if the LLM hallucinated a page."""
    if not answer_text:
        return answer_text

    def _replace_bracket(match: re.Match) -> str:
        nums = [int(n) for n in re.findall(r"\d+", match.group(1))]
        kept = [n for n in nums if n in valid_pages]
        if not kept:
            return ""
        deduped = sorted(set(kept))
        if len(deduped) == 1:
            return f"[Page {deduped[0]}]"
        return f"[Pages {', '.join(map(str, deduped))}]"

    cleaned = re.sub(r"\[Pages?\s+([0-9,\s]+)\]", _replace_bracket, answer_text, flags=re.IGNORECASE)
    cleaned = re.sub(r" +([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned.strip()


def _is_insufficient_evidence_answer(answer_text: str) -> bool:
    lowered = answer_text.lower()
    markers = (
        "could not find enough information",
        "could not find information",
        "does not contain enough information",
        "not mentioned in the document",
        "no information regarding",
        "cannot determine from the provided",
        "insufficient information",
    )
    return any(m in lowered for m in markers)


def validate_and_format_citations(
    raw_answer: str,
    selected_chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Validate inline and structured citations strictly against retrieved chunks,
    deduplicate repeated page citations, and preserve API compatibility.
    """
    cleaned_answer = clean_plain_text_response(raw_answer)
    chunks = selected_chunks or []

    if not chunks:
        return {
            "answer": cleaned_answer or "I could not find enough information in the document to answer that.",
            "citations": [],
            "detailedCitations": [],
        }

    valid_pages: set[int] = {int(c.get("pageNumber") or 1) for c in chunks}
    cleaned_answer = _strip_invalid_page_citations(cleaned_answer, valid_pages)

    cited_in_text = [p for p in _extract_cited_page_numbers(cleaned_answer) if p in valid_pages]

    if _is_insufficient_evidence_answer(cleaned_answer) and not cited_in_text:
        return {
            "answer": cleaned_answer,
            "citations": [],
            "detailedCitations": [],
        }

    target_pages = sorted(set(cited_in_text)) if cited_in_text else sorted(valid_pages)
    target_page_set = set(target_pages)

    # Deduplicate repeated page citations per (file_id, page_number), choosing highest-signal chunk
    modality_rank = {"chart": 0, "table": 1, "image": 2, "text": 3}
    best_per_page: dict[tuple[str, int], dict[str, Any]] = {}

    for chunk in chunks:
        page_num = int(chunk.get("pageNumber") or 1)
        if page_num not in target_page_set:
            continue
        file_id = str(chunk.get("fileId") or "")
        key = (file_id, page_num)
        existing = best_per_page.get(key)
        if existing is None:
            best_per_page[key] = chunk
        else:
            curr_score = float(chunk.get("rerankScore") or chunk.get("rrfScore") or chunk.get("similarity") or 0.0)
            prev_score = float(existing.get("rerankScore") or existing.get("rrfScore") or existing.get("similarity") or 0.0)
            curr_prio = modality_rank.get(str(chunk.get("modality") or "text"), 3)
            prev_prio = modality_rank.get(str(existing.get("modality") or "text"), 3)
            if (curr_score, -curr_prio) > (prev_score, -prev_prio):
                best_per_page[key] = chunk

    detailed_citations = [
        {
            "file_id": str(chunk.get("fileId") or ""),
            "page_number": int(chunk.get("pageNumber") or 1),
            "chunk_id": str(chunk.get("id") or ""),
            "modality": str(chunk.get("modality") or "text"),
        }
        for _, chunk in sorted(best_per_page.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    ]

    return {
        "answer": cleaned_answer,
        "citations": target_pages,
        "detailedCitations": detailed_citations,
    }
