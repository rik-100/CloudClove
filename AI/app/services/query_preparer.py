import logging
import re
from typing import Any

from google.genai import types

from app.config import get_settings
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)

_FOLLOWUP_PATTERN = re.compile(
    r"\b(it|its|they|them|their|theirs|this|that|these|those|he|she|his|her|former|latter|above|same|compare|difference|more)\b",
    flags=re.IGNORECASE,
)


def _needs_contextual_rewrite(question: str, history: list[dict[str, str]]) -> bool:
    if not history:
        return False
    words = question.split()
    if len(words) <= 7:
        return True
    if _FOLLOWUP_PATTERN.search(question):
        return True
    return False


async def prepare_retrieval_query(
    question: str,
    history: list[dict[str, str]] | None = None,
) -> tuple[str, bool]:
    """
    Normalize the user question and resolve conversational follow-up references
    into a standalone retrieval query only when needed.
    Returns (retrieval_query, was_rewritten).
    """
    normalized = re.sub(r"\s+", " ", (question or "")).strip()
    if not normalized:
        raise ValueError("A valid question string is required")

    recent_history = [
        m for m in (history or [])[-6:] if m.get("content") and m.get("role") in ("user", "assistant")
    ]
    if not _needs_contextual_rewrite(normalized, recent_history):
        return normalized, False

    settings = get_settings()
    if not settings.get_google_api_key():
        return normalized, False

    history_lines = [
        f"{'Assistant' if m['role'] == 'assistant' else 'User'}: {m['content'][:600]}"
        for m in recent_history
    ]
    prompt = (
        "Given the recent conversation history and the latest user question, decide whether the latest "
        "question depends on prior turns (e.g. uses pronouns like 'it', 'they', 'that', or omits the subject).\n"
        "- If it is already a standalone question, set needs_rewrite=false and return the original question.\n"
        "- If it depends on prior context, rewrite it into a concise, self-contained search query preserving all key entities, years, and metrics.\n"
        'Return strictly valid JSON: {"needs_rewrite": boolean, "standalone_query": "string"}\n\n'
        "Conversation History:\n"
        + "\n".join(history_lines)
        + f"\n\nLatest Question: {normalized}"
    )

    try:
        response = await generate_content_with_retry(
            model_name=settings.llm_model or "gemini-3.8-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                max_output_tokens=256,
            ),
            operation="prepare_query",
        )
        payload = extract_json_payload(response.text or "{}")
        if isinstance(payload, dict):
            needs_rewrite = bool(payload.get("needs_rewrite", False))
            rewritten = re.sub(r"\s+", " ", str(payload.get("standalone_query") or "")).strip()
            if needs_rewrite and rewritten and rewritten.lower() != normalized.lower():
                return rewritten, True
    except Exception as err:
        logger.warning(f"[QueryPreparer] Contextual rewrite skipped due to error: {err}")

    return normalized, False
