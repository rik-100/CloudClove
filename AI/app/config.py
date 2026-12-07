from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    """Centralized configuration loaded from AI/.env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    port: int = Field(default=5001, alias="PORT")
    database_url: str = Field(default="", alias="DATABASE_URL")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")

    # Preserve configured Gemini models and embedding dimension
    llm_model: str = Field(default="gemini-3.8-flash", alias="LLM_MODEL")
    vision_model: str = Field(default="gemini-3.8-flash", alias="VISION_MODEL")
    rerank_model: str = Field(default="gemini-3.8-flash", alias="RERANK_MODEL")
    embedding_model: str = Field(default="gemini-embedding-2", alias="EMBEDDING_MODEL")
    embedding_dimension: int = Field(default=768, alias="EMBEDDING_DIMENSION")

    ai_service_api_key: str = Field(default="", alias="AI_SERVICE_API_KEY")
    server_url: str = Field(default="http://localhost:4000", alias="SERVER_URL")

    # S3 / MinIO Object Storage for rendered PDF page assets
    aws_s3_bucket: str = Field(default="", alias="AWS_S3_BUCKET")
    aws_region: str = Field(default="us-east-1", alias="AWS_REGION")
    aws_endpoint_url_s3: str = Field(default="", alias="AWS_ENDPOINT_URL_S3")
    aws_access_key_id: str = Field(default="", alias="AWS_ACCESS_KEY_ID")
    aws_secret_access_key: str = Field(default="", alias="AWS_SECRET_ACCESS_KEY")
    s3_ai_prefix: str = Field(default="ai-assets", alias="S3_AI_PREFIX")

    # Ingestion Configuration
    chunk_size: int = Field(default=1000, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=200, alias="CHUNK_OVERLAP")
    pdf_render_dpi: int = Field(default=150, alias="PDF_RENDER_DPI")
    max_image_dimension: int = Field(default=1600, alias="MAX_IMAGE_DIMENSION")
    pdf_download_timeout: float = Field(default=90.0, alias="PDF_DOWNLOAD_TIMEOUT")
    max_pdf_bytes: int = Field(default=104_857_600, alias="MAX_PDF_BYTES")
    ingestion_page_batch_size: int = Field(default=5, alias="INGESTION_PAGE_BATCH_SIZE")
    ingestion_max_concurrency: int = Field(default=4, alias="INGESTION_MAX_CONCURRENCY")
    embedding_batch_size: int = Field(default=16, alias="EMBEDDING_BATCH_SIZE")
    stale_processing_minutes: int = Field(default=30, alias="STALE_PROCESSING_MINUTES")
    enable_vision_analysis: bool = Field(default=True, alias="ENABLE_VISION_ANALYSIS")
    temp_dir: str = Field(default="", alias="TEMP_DIR")

    # RAG Retrieval & Reranking Configuration
    top_k: int = Field(default=5, alias="TOP_K")
    hybrid_candidate_k: int = Field(default=15, alias="HYBRID_CANDIDATE_K")
    rrf_k: int = Field(default=60, alias="RRF_K")
    enable_reranking: bool = Field(default=True, alias="ENABLE_RERANKING")
    rerank_candidate_limit: int = Field(default=20, alias="RERANK_CANDIDATE_LIMIT")
    rerank_min_score: float = Field(default=0.15, alias="RERANK_MIN_SCORE")
    max_context_chunks: int = Field(default=8, alias="MAX_CONTEXT_CHUNKS")
    max_context_chars: int = Field(default=16000, alias="MAX_CONTEXT_CHARS")
    max_page_images: int = Field(default=4, alias="MAX_PAGE_IMAGES")

    # Resiliency / Retry Configuration
    gemini_max_retries: int = Field(default=3, alias="GEMINI_MAX_RETRIES")
    gemini_retry_base_delay: float = Field(default=1.0, alias="GEMINI_RETRY_BASE_DELAY")
    s3_max_retries: int = Field(default=3, alias="S3_MAX_RETRIES")

    def get_google_api_key(self) -> str:
        return (self.google_api_key or self.gemini_api_key or "").strip()

    def is_s3_configured(self) -> bool:
        return bool(
            self.aws_s3_bucket.strip()
            and self.aws_access_key_id.strip()
            and self.aws_secret_access_key.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
