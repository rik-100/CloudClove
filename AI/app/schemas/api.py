from typing import Any, Literal
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class IngestRequest(BaseModel):
    fileId: str = Field(..., min_length=1)
    fileName: str = ""
    fileUrl: str = Field(..., min_length=1)
    forceReindex: bool = False


class IngestResponse(BaseModel):
    success: bool
    alreadyIndexed: bool = False
    status: str = "completed"
    message: str
    fileId: str
    fileName: str = ""
    chunkCount: int
    numPages: int | None = None
    modalityCounts: dict[str, int] = Field(default_factory=dict)
    extractionErrors: list[dict[str, Any]] = Field(default_factory=list)


class ChatRequest(BaseModel):
    fileId: str | None = None
    folderId: str | None = None
    ownerId: str | None = None
    question: str = Field(..., min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)
    fileName: str = ""
    topK: int | None = None


class RetrievedChunkPreview(BaseModel):
    chunkId: str | None = None
    chunkIndex: int
    pageNumber: int = 1
    modality: str = "text"
    similarity: float
    rerankScore: float | None = None
    rrfScore: float | None = None
    contentPreview: str
    s3Key: str | None = None
    fileId: str | None = None
    fileName: str | None = None


class CitationDetail(BaseModel):
    file_id: str
    page_number: int
    chunk_id: str
    modality: str


class ChatResponse(BaseModel):
    success: bool
    answer: str
    citations: list[int] = Field(default_factory=list)
    detailedCitations: list[CitationDetail] = Field(default_factory=list)
    chunks: list[RetrievedChunkPreview] = Field(default_factory=list)
    fileId: str | None = None
    retrievalQuery: str | None = None


class StatusResponse(BaseModel):
    fileId: str
    isIndexed: bool
    chunkCount: int
    status: str = "pending"
    numPages: int | None = None
    modalityCounts: dict[str, int] = Field(default_factory=dict)
    errorMessage: str | None = None
    updatedAt: str | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "AI"
    architecture: str = "multimodal-rag"
    model: str
    embeddingModel: str
    s3Enabled: bool = False
    timestamp: str
