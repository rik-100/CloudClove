import asyncio
import logging
import os
import re
from typing import Any

from google.genai import types

from app.config import get_settings
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)


def clean_extracted_text(text: str) -> str:
    """Clean PDF extraction artifacts while preserving paragraph structure."""
    if not text:
        return ""
    cleaned = text.replace("\x00", "")
    cleaned = re.sub(r"\r\n?", "\n", cleaned)
    # Rejoin soft hyphenations across line breaks
    cleaned = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def chunk_text(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[str]:
    """Split text into semantically coherent overlapping chunks along paragraph/sentence boundaries."""
    cleaned = clean_extracted_text(text)
    if not cleaned:
        return []

    settings = get_settings()
    size = max(100, chunk_size or settings.chunk_size)
    overlap = max(0, min(chunk_overlap if chunk_overlap is not None else settings.chunk_overlap, size // 2))

    if len(cleaned) <= size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total = len(cleaned)

    while start < total:
        end = min(total, start + size)
        if end < total:
            window = cleaned[start:end]
            para_idx = window.rfind("\n\n")
            sent_idx = max(window.rfind(". "), window.rfind("? "), window.rfind("! "))
            line_idx = window.rfind("\n")
            space_idx = window.rfind(" ")

            if para_idx > size * 0.4:
                end = start + para_idx + 2
            elif sent_idx > size * 0.4:
                end = start + sent_idx + 2
            elif line_idx > size * 0.4:
                end = start + line_idx + 1
            elif space_idx > size * 0.3:
                end = start + space_idx + 1

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total:
            break
        start = max(start + 1, end - overlap)

    return chunks


def _looks_like_heading(block_text: str, font_size: float, median_font: float) -> bool:
    single = block_text.strip()
    if not single or "\n" in single and len(single) > 120:
        return False
    if len(single) > 110:
        return False
    if font_size >= median_font * 1.18 and len(single) >= 3:
        return True
    if re.match(r"^(?:\d+(?:\.\d+)*\.?\s+|Chapter\s+\d+|Section\s+\d+|[A-Z][A-Z0-9\s\-:&]{4,60}$)", single):
        return True
    return False


def _segment_blocks_by_section(
    text_blocks: list[dict[str, Any]],
    median_font: float,
    raw_text: str,
) -> list[tuple[str | None, str]]:
    """Group reading-order blocks under detected section headings."""
    if not text_blocks:
        cleaned = clean_extracted_text(raw_text)
        return [(None, cleaned)] if cleaned else []

    sections: list[tuple[str | None, list[str]]] = []
    current_heading: str | None = None
    current_parts: list[str] = []

    for block in text_blocks:
        b_text = clean_extracted_text(block.get("text", ""))
        if not b_text:
            continue
        font_size = float(block.get("font_size") or median_font or 11.0)
        if _looks_like_heading(b_text, font_size, median_font):
            if current_parts:
                sections.append((current_heading, current_parts))
                current_parts = []
            current_heading = b_text.splitlines()[0].strip()
            current_parts.append(b_text)
        else:
            current_parts.append(b_text)

    if current_parts:
        sections.append((current_heading, current_parts))

    return [(heading, "\n\n".join(parts)) for heading, parts in sections if parts]


async def _ocr_scanned_page(page_info: dict[str, Any]) -> str:
    """Use Gemini Vision as OCR fallback for scanned/low-text pages."""
    settings = get_settings()
    img_path = page_info.get("rendered_image_path")
    if (
        not settings.enable_vision_analysis
        or not settings.get_google_api_key()
        or not img_path
        or not os.path.exists(img_path)
    ):
        return ""

    with open(img_path, "rb") as f:
        page_png = f.read()

    page_num = page_info["page_number"]
    prompt = (
        f"Transcribe all readable body text and headings on page {page_num} in natural reading order. "
        "Do not transcribe charts or table cells that belong to structured figures unless needed for prose context. "
        'Return strictly valid JSON: {"text": "..."} with empty string if no readable text exists.'
    )

    response = await generate_content_with_retry(
        model_name=settings.vision_model or settings.llm_model,
        contents=[
            types.Part.from_bytes(data=page_png, mime_type="image/png"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
        ),
        operation=f"ocr_page_{page_num}",
    )
    payload = extract_json_payload(response.text or "{}")
    if isinstance(payload, dict):
        return clean_extracted_text(str(payload.get("text") or ""))
    return ""


async def extract_text_from_pages(
    file_id: str,
    file_name: str,
    doc_title: str | None,
    num_pages: int,
    pages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Extract reading-order text chunks from a batch of pages.
    Falls back to Gemini Vision OCR for scanned/low-text non-blank pages.
    """
    settings = get_settings()
    semaphore = asyncio.Semaphore(max(1, settings.ingestion_max_concurrency))
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    async def _process_page(page_info: dict[str, Any]) -> None:
        page_num = int(page_info["page_number"])
        if page_info.get("is_blank"):
            return

        raw_text = (page_info.get("raw_text") or "").strip()
        has_visuals = (page_info.get("raw_image_count", 0) > 0) or (page_info.get("drawing_count", 0) > 0)
        is_scanned_candidate = bool(page_info.get("is_scanned_candidate")) or (
            bool(page_info.get("is_low_text")) and has_visuals
        )
        s3_key = page_info.get("s3_key")

        # 1. Native PyMuPDF text extraction with section preservation
        if raw_text:
            sections = _segment_blocks_by_section(
                text_blocks=page_info.get("text_blocks") or [],
                median_font=float(page_info.get("median_font_size") or 11.0),
                raw_text=raw_text,
            )
            for heading, sec_text in sections:
                for piece in chunk_text(sec_text):
                    content = piece
                    if heading and not piece.startswith(heading):
                        content = f"Section: {heading}\n{piece}"
                    results.append(
                        {
                            "file_id": file_id,
                            "page_number": page_num,
                            "modality": "text",
                            "content": content,
                            "s3_key": s3_key,
                            "extraction_source": "pymupdf",
                            "section_heading": heading,
                            "metadata": {
                                "fileName": file_name,
                                "title": doc_title,
                                "numPages": num_pages,
                                "pageNumber": page_num,
                                "modality": "text",
                                "sectionHeading": heading,
                                "ocr": False,
                                "s3Key": s3_key,
                                "charCount": len(content),
                            },
                        }
                    )

        # 2. Scanned / low-text OCR fallback
        if is_scanned_candidate and settings.enable_vision_analysis:
            try:
                async with semaphore:
                    ocr_text = await _ocr_scanned_page(page_info)
                if ocr_text and len(ocr_text) > len(raw_text) + 20:
                    for piece in chunk_text(ocr_text):
                        results.append(
                            {
                                "file_id": file_id,
                                "page_number": page_num,
                                "modality": "text",
                                "content": piece,
                                "s3_key": s3_key,
                                "extraction_source": "gemini_ocr",
                                "metadata": {
                                    "fileName": file_name,
                                    "title": doc_title,
                                    "numPages": num_pages,
                                    "pageNumber": page_num,
                                    "modality": "text",
                                    "ocr": True,
                                    "s3Key": s3_key,
                                    "charCount": len(piece),
                                },
                            }
                        )
            except Exception as err:
                logger.warning(f"[TextExtractor] OCR fallback failed on page {page_num}: {err}")
                errors.append(
                    {
                        "page_number": page_num,
                        "modality": "text",
                        "branch": "extract_text",
                        "error": str(err),
                        "critical": False,
                    }
                )

    await asyncio.gather(*(_process_page(p) for p in pages))
    return results, errors
