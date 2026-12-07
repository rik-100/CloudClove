import logging
from typing import Any

from google.genai import types

from app.config import get_settings
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)


async def rerank_candidates(
    question: str,
    candidates: list[dict[str, Any]],
    retrieval_query: str | None = None,
    candidate_limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Rerank RRF-fused multimodal candidates using Gemini without altering original chunk data.
    """
    settings = get_settings()
    limit = candidate_limit or settings.rerank_candidate_limit or 20
    bounded = list(candidates[:limit])

    if not bounded:
        return []
    if len(bounded) <= 1 or not settings.enable_reranking:
        return bounded

    if not settings.get_google_api_key():
        return bounded

    model_name = settings.rerank_model or settings.llm_model or "gemini-3.8-flash"
    effective_query = (
        f"Original Question: {question}\nResolved Search Query: {retrieval_query}"
        if retrieval_query and retrieval_query.strip() != question.strip()
        else f"Question: {question}"
    )

    formatted_items = []
    for idx, c in enumerate(bounded):
        snippet = (c.get("content") or "")[:900].replace("\n", " ")
        formatted_items.append(
            f"[{idx}] (File: {c.get('fileName') or c.get('fileId')}, "
            f"Page {c.get('pageNumber', 1)}, Modality: {c.get('modality', 'text')}): {snippet}"
        )

    prompt = (
        "Score how relevant each candidate chunk is for accurately answering the user's question.\n"
        "Consider all modalities (text, table, chart, image) and prefer chunks that directly provide "
        "answers, exact values, trends, comparisons, or necessary supporting evidence.\n"
        f"{effective_query}\n\n"
        "Candidates:\n"
        + "\n".join(formatted_items)
        + "\n\nReturn strictly valid JSON: "
        '{"scores": [{"index": 0, "score": 0.95}, ...]} '
        "with a score in [0.0, 1.0] for every candidate index."
    )

    try:
        response = await generate_content_with_retry(
            model_name=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
            ),
            operation="rerank_candidates",
        )
        payload = extract_json_payload(response.text or "{}")
        score_map: dict[int, float] = {}
        for item in payload.get("scores", []):
            if not isinstance(item, dict) or "index" not in item or "score" not in item:
                continue
            idx = int(item["index"])
            if 0 <= idx < len(bounded):
                score = float(item["score"])
                score_map[idx] = max(0.0, min(1.0, score))

        if not score_map:
            return bounded

        scored_candidates: list[dict[str, Any]] = []
        for idx, c in enumerate(bounded):
            copy_c = dict(c)
            copy_c["rerankScore"] = score_map.get(idx, 0.0)
            scored_candidates.append(copy_c)

        return sorted(
            scored_candidates,
            key=lambda c: (float(c.get("rerankScore") or 0.0), float(c.get("rrfScore") or 0.0)),
            reverse=True,
        )
    except Exception as err:
        logger.warning(f"[Reranker] Falling back to RRF ranking due to error: {err}")
        return bounded
