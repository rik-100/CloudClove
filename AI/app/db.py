import logging
from psycopg_pool import AsyncConnectionPool
from pgvector.psycopg import register_vector_async
from app.config import get_settings

logger = logging.getLogger(__name__)

_pool: AsyncConnectionPool | None = None


async def _configure_connection(conn) -> None:
    await register_vector_async(conn)


async def init_db() -> None:
    """Initialize the async PostgreSQL pool, pgvector extension, and multimodal schema."""
    global _pool
    settings = get_settings()

    if not settings.database_url:
        logger.warning("[AI DB] DATABASE_URL is not configured. Database initialization skipped.")
        return

    if _pool is None:
        _pool = AsyncConnectionPool(
            conninfo=settings.database_url,
            min_size=1,
            max_size=10,
            open=False,
            configure=_configure_connection,
        )
        await _pool.open()

    async with _pool.connection() as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.commit()

        dim = settings.embedding_dimension
        await conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                file_id UUID NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                chunk_index INT NOT NULL,
                page_number INT NOT NULL DEFAULT 1,
                modality TEXT NOT NULL DEFAULT 'text',
                content TEXT NOT NULL,
                s3_key TEXT,
                embedding vector({dim}),
                metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

        # Safe additive migrations for existing document_chunks tables
        await conn.execute(
            "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS page_number INT NOT NULL DEFAULT 1;"
        )
        await conn.execute(
            "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS modality TEXT NOT NULL DEFAULT 'text';"
        )
        await conn.execute(
            "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS s3_key TEXT;"
        )
        await conn.execute(
            "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;"
        )

        # Document ingestion lifecycle tracking table
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS document_index_status (
                file_id UUID PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'pending',
                num_pages INT,
                chunk_count INT NOT NULL DEFAULT 0,
                modality_counts JSONB NOT NULL DEFAULT '{}'::jsonb,
                extraction_errors JSONB NOT NULL DEFAULT '[]'::jsonb,
                error_message TEXT,
                started_at TIMESTAMPTZ,
                completed_at TIMESTAMPTZ,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

        # Indexes for scoped vector search, modality filtering, and full-text search
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_file ON document_chunks (file_id);"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_file_idx ON document_chunks (file_id, chunk_index);"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_page ON document_chunks (file_id, page_number);"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_modality ON document_chunks (file_id, modality);"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_chunks_fts ON document_chunks USING GIN (to_tsvector('english', coalesce(content, '')));"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_index_status_status ON document_index_status (status);"
        )
        await conn.commit()

        # Vector HNSW index (safe fallback if pgvector version/extension does not support HNSW)
        try:
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_doc_chunks_embedding_hnsw "
                "ON document_chunks USING hnsw (embedding vector_cosine_ops);"
            )
            await conn.commit()
        except Exception as err:
            await conn.rollback()
            logger.warning(f"[AI DB] HNSW index creation skipped: {err}")

    logger.info("[AI DB] PostgreSQL pool and multimodal tables initialized.")


async def close_db() -> None:
    """Close the async PostgreSQL connection pool."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        logger.info("[AI DB] PostgreSQL pool closed.")


def get_pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialized. Check DATABASE_URL in AI/.env.")
    return _pool
