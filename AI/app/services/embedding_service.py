import logging
from typing import Any

from app.config import get_settings
from app.services.gemini_client import embed_content_with_retry

logger = logging.getLogger(__name__)


def _validate_vector(vec: list[float], expected_dim: int, label: str) -> list[float]:
    if not isinstance(vec, list) or len(vec) != expected_dim:
        actual = len(vec) if isinstance(vec, list) else type(vec).__name__
        raise ValueError(
            f"Embedding dimension mismatch for {label}: expected {expected_dim}, got {actual}."
        )
    return [float(x) for x in vec]


async def generate_query_embedding(text: str) -> list[float]:
    """Generate a query embedding using the configured Gemini embedding model."""
    if not text or not text.strip():
        raise ValueError("Query text is required for embedding generation.")

    settings = get_settings()
    model_name = settings.embedding_model or "gemini-embedding-2"
    dim = settings.embedding_dimension
    formatted_query = f"task: question answering | query: {text.strip()}"

    res = await embed_content_with_retry(
        contents=formatted_query,
        model_name=model_name,
        output_dimensionality=dim,
        operation="query_embedding",
    )
    vec = list(res.embeddings[0].values)
    return _validate_vector(vec, dim, "query")


async def generate_chunk_embeddings(
    chunks: list[dict[str, Any]],
    batch_size: int | None = None,
) -> list[list[float]]:
    """
    Generate unified-space textual embeddings for every valid searchable chunk.
    For charts, images, and tables, their rich textual descriptions/representations
    are embedded (never raw pixel bytes).
    """
    if not chunks:
        return []

    settings = get_settings()
    model_name = settings.embedding_model or "gemini-embedding-2"
    dim = settings.embedding_dimension
    eff_batch = max(1, batch_size or settings.embedding_batch_size)

    embeddings: list[list[float]] = []

    for start in range(0, len(chunks), eff_batch):
        batch = chunks[start : start + eff_batch]
        batch_contents: list[str] = []
        for chunk in batch:
            meta = chunk.get("metadata") or {}
            title = meta.get("title") or meta.get("fileName") or "none"
            modality = chunk.get("modality") or "text"
            page_num = chunk.get("page_number") or 1
            text_body = str(chunk.get("content") or "").strip()
            batch_contents.append(
                f"title: {title} | modality: {modality} | page: {page_num} | text: {text_body}"
            )

        res = await embed_content_with_retry(
            contents=batch_contents,
            model_name=model_name,
            output_dimensionality=dim,
            operation=f"chunk_embeddings_batch_{start // eff_batch + 1}",
        )

        batch_vecs = [list(emb.values) for emb in res.embeddings]
        if len(batch_vecs) != len(batch):
            raise RuntimeError(
                f"Embedding batch size mismatch: sent {len(batch)}, received {len(batch_vecs)}."
            )

        for offset, vec in enumerate(batch_vecs):
            chunk_id = batch[offset].get("id") or f"idx_{start + offset}"
            embeddings.append(_validate_vector(vec, dim, f"chunk {chunk_id}"))

    return embeddings
