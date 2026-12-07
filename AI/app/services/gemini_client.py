import asyncio
import json
import logging
import random
import re
import time
from typing import Any

from google import genai
from google.genai import types

from app.config import get_settings

logger = logging.getLogger(__name__)


def get_genai_client() -> genai.Client:
    """Return a configured Google GenAI client."""
    settings = get_settings()
    api_key = settings.get_google_api_key()
    if not api_key:
        raise ValueError("GOOGLE_API_KEY is not set in AI/.env.")
    return genai.Client(api_key=api_key)


def _is_retryable_error(err: Exception) -> bool:
    msg = str(err).lower()
    retry_markers = (
        "429",
        "rate limit",
        "resource_exhausted",
        "quota",
        "503",
        "502",
        "504",
        "unavailable",
        "timeout",
        "timed out",
        "connection",
        "temporarily",
    )
    return any(marker in msg for marker in retry_markers)


def extract_json_payload(raw_text: str) -> Any:
    """Parse JSON reliably even if wrapped in markdown fences or surrounding text."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty JSON response from Gemini")

    # Strip ```json ... ``` fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Attempt to locate the outermost JSON object or array
        start_obj = text.find("{")
        start_arr = text.find("[")
        starts = [pos for pos in (start_obj, start_arr) if pos != -1]
        if not starts:
            raise
        start = min(starts)
        end_obj = text.rfind("}")
        end_arr = text.rfind("]")
        end = max(end_obj, end_arr)
        if end > start:
            return json.loads(text[start : end + 1])
        raise


def _log_usage(operation: str, model: str, elapsed_ms: float, response: Any) -> None:
    usage = getattr(response, "usage_metadata", None)
    if usage:
        prompt_tokens = getattr(usage, "prompt_token_count", None)
        output_tokens = getattr(usage, "candidates_token_count", None)
        total_tokens = getattr(usage, "total_token_count", None)
        logger.info(
            f"[GeminiUsage] op={operation} model={model} elapsed_ms={elapsed_ms:.1f} "
            f"prompt_tokens={prompt_tokens} output_tokens={output_tokens} total_tokens={total_tokens}"
        )
    else:
        logger.info(f"[GeminiUsage] op={operation} model={model} elapsed_ms={elapsed_ms:.1f}")


async def generate_content_with_retry(
    *,
    contents: Any,
    model_name: str,
    config: types.GenerateContentConfig | None = None,
    operation: str = "generate_content",
    fallback_models: list[str] | None = None,
) -> Any:
    """Execute Gemini generate_content with exponential backoff, jitter, and optional model fallback."""
    settings = get_settings()
    client = get_genai_client()
    max_retries = max(1, settings.gemini_max_retries)
    base_delay = max(0.2, settings.gemini_retry_base_delay)

    models_to_try = [model_name]
    for fb in fallback_models or []:
        if fb and fb not in models_to_try:
            models_to_try.append(fb)

    last_error: Exception | None = None
    for candidate_model in models_to_try:
        for attempt in range(max_retries):
            started = time.perf_counter()

            def _call(m: str = candidate_model):
                return client.models.generate_content(
                    model=m,
                    contents=contents,
                    config=config,
                )

            try:
                response = await asyncio.to_thread(_call)
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                _log_usage(operation, candidate_model, elapsed_ms, response)
                return response
            except Exception as err:
                last_error = err
                if attempt < max_retries - 1 and _is_retryable_error(err):
                    delay = base_delay * (2**attempt) + random.uniform(0.05, 0.35)
                    logger.warning(
                        f"[GeminiRetry] op={operation} model={candidate_model} attempt={attempt + 1}/{max_retries} "
                        f"retrying in {delay:.2f}s due to: {err}"
                    )
                    await asyncio.sleep(delay)
                    continue
                logger.warning(
                    f"[GeminiError] op={operation} model={candidate_model} failed on attempt {attempt + 1}: {err}"
                )
                break

    raise RuntimeError(f"Gemini {operation} failed after retries: {last_error}") from last_error


async def embed_content_with_retry(
    *,
    contents: Any,
    model_name: str,
    output_dimensionality: int,
    operation: str = "embed_content",
) -> Any:
    """Execute Gemini embed_content with exponential backoff and timing logs."""
    settings = get_settings()
    client = get_genai_client()
    max_retries = max(1, settings.gemini_max_retries)
    base_delay = max(0.2, settings.gemini_retry_base_delay)

    last_error: Exception | None = None
    for attempt in range(max_retries):
        started = time.perf_counter()

        def _embed():
            return client.models.embed_content(
                model=model_name,
                contents=contents,
                config=types.EmbedContentConfig(
                    output_dimensionality=output_dimensionality,
                ),
            )

        try:
            res = await asyncio.to_thread(_embed)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            logger.info(f"[GeminiUsage] op={operation} model={model_name} elapsed_ms={elapsed_ms:.1f}")
            return res
        except Exception as err:
            last_error = err
            if attempt < max_retries - 1 and _is_retryable_error(err):
                delay = base_delay * (2**attempt) + random.uniform(0.05, 0.35)
                logger.warning(
                    f"[GeminiRetry] op={operation} attempt={attempt + 1}/{max_retries} "
                    f"retrying in {delay:.2f}s due to: {err}"
                )
                await asyncio.sleep(delay)
                continue
            break

    raise RuntimeError(f"Gemini {operation} failed after retries: {last_error}") from last_error
