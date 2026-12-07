from typing import Any, Literal
from pydantic import BaseModel, Field

Modality = Literal["text", "table", "chart", "image"]
IndexStatusType = Literal["pending", "processing", "completed", "failed"]


class PageLayoutInfo(BaseModel):
    """Lightweight metadata for a single PDF page; avoids storing binary payloads in graph state."""

    page_number: int = Field(..., ge=1)
    width: float
    height: float
    char_count: int = 0
    raw_text: str = ""
    text_blocks: list[dict[str, Any]] = Field(default_factory=list)
    image_bboxes: list[list[float]] = Field(default_factory=list)
    table_bboxes: list[list[float]] = Field(default_factory=list)
    drawing_count: int = 0
    table_count_hint: int = 0
    has_text: bool = False
    has_tables: bool = False
    has_charts: bool = False
    has_images: bool = False
    is_low_text: bool = False
    rendered_image_path: str | None = None
    s3_key: str | None = None


class RawExtractionItem(BaseModel):
    """Intermediate extracted content unit before normalization and validation."""

    file_id: str
    page_number: int = Field(..., ge=1)
    modality: Modality
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    bbox: list[float] | None = None
    s3_key: str | None = None
    extraction_source: str = ""
    section_heading: str | None = None


class ExtractionBranchError(BaseModel):
    """Error recorded by an independent extraction branch."""

    page_number: int | None = None
    modality: str
    branch: str
    error: str
    critical: bool = False


class NormalizedChunk(BaseModel):
    """Unified, independently searchable multimodal document chunk."""

    id: str
    file_id: str
    chunk_index: int = Field(..., ge=0)
    page_number: int = Field(..., ge=1)
    modality: Modality
    content: str = Field(..., min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    s3_key: str | None = None
