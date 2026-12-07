import asyncio
import logging
import os
import statistics
from pathlib import Path
from typing import Any

import pymupdf as fitz  # PyMuPDF
import httpx

from app.config import get_settings
from app.services.storage_service import build_page_image_s3_key, upload_file_path

logger = logging.getLogger(__name__)


async def download_pdf_to_file(file_url: str, dest_path: str) -> int:
    """Download a PDF from a presigned URL to disk and validate its PDF header."""
    settings = get_settings()
    timeout = settings.pdf_download_timeout
    max_bytes = settings.max_pdf_bytes

    last_error: Exception | None = None
    for attempt in range(3):
        try:
            total_bytes = 0
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                async with client.stream("GET", file_url) as response:
                    response.raise_for_status()
                    with open(dest_path, "wb") as f:
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            total_bytes += len(chunk)
                            if total_bytes > max_bytes:
                                raise ValueError(
                                    f"PDF exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB."
                                )
                            f.write(chunk)

            if total_bytes < 8:
                raise ValueError("Downloaded file is empty or too small to be a valid PDF.")

            with open(dest_path, "rb") as f:
                header = f.read(1024)
            if b"%PDF-" not in header:
                raise ValueError("Downloaded file is not a valid PDF document (missing %PDF- signature).")

            return total_bytes
        except ValueError:
            raise
        except Exception as err:
            last_error = err
            if attempt == 2:
                break
            await asyncio.sleep(0.5 * (2**attempt))

    raise RuntimeError(f"Failed to download PDF from storage URL: {last_error}") from last_error


def _extract_text_blocks_with_fonts(page: fitz.Page) -> tuple[str, list[dict[str, Any]], float]:
    """Extract ordered text blocks along with bounding boxes and dominant font sizes."""
    page_dict = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
    blocks_out: list[dict[str, Any]] = []
    all_font_sizes: list[float] = []

    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        lines_text: list[str] = []
        block_font_sizes: list[float] = []
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_parts: list[str] = []
            for span in spans:
                txt = span.get("text", "")
                if txt:
                    line_parts.append(txt)
                    size = float(span.get("size") or 0.0)
                    if size > 0 and txt.strip():
                        block_font_sizes.append(size)
                        all_font_sizes.append(size)
            joined = "".join(line_parts).strip()
            if joined:
                lines_text.append(joined)

        block_text = "\n".join(lines_text).strip()
        if not block_text:
            continue

        bbox = [round(float(v), 2) for v in block.get("bbox", [0, 0, 0, 0])]
        avg_font = round(sum(block_font_sizes) / len(block_font_sizes), 2) if block_font_sizes else 11.0
        blocks_out.append(
            {
                "bbox": bbox,
                "text": block_text,
                "font_size": avg_font,
            }
        )

    # Reading order sort: top-to-bottom, then left-to-right (quantized y-bands)
    blocks_out.sort(key=lambda b: (round(b["bbox"][1] / 12.0), b["bbox"][0]))
    median_font = float(statistics.median(all_font_sizes)) if all_font_sizes else 11.0
    raw_text = "\n\n".join(b["text"] for b in blocks_out).strip()
    return raw_text, blocks_out, median_font


def _extract_meaningful_image_bboxes(page: fitz.Page) -> tuple[list[list[float]], int]:
    """Detect embedded image bounding boxes, filtering out tiny decorative 1px/icon images."""
    raw_images = page.get_images(full=True)
    bboxes: list[list[float]] = []
    seen: set[tuple[float, float, float, float]] = set()

    for img_info in raw_images:
        xref = img_info[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        for rect in rects:
            if rect.width < 28 or rect.height < 28:
                continue
            key = (round(rect.x0, 1), round(rect.y0, 1), round(rect.x1, 1), round(rect.y1, 1))
            if key not in seen:
                seen.add(key)
                bboxes.append([round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2)])

    return bboxes, len(raw_images)


def find_page_tables(page: fitz.Page):
    """Run PyMuPDF table finder with use_layout=False when supported to avoid optional layout DLL issues."""
    try:
        return page.find_tables(use_layout=False)
    except TypeError:
        return page.find_tables()


def parse_pdf_structure(pdf_path: str) -> dict[str, Any]:
    """Open and validate PDF using PyMuPDF and extract page-level layout & modality hints."""
    try:
        doc = fitz.open(pdf_path)
    except Exception as err:
        raise ValueError(f"Invalid or corrupted PDF file: {err}") from err

    try:
        if doc.is_encrypted and doc.needs_pass:
            raise ValueError("PDF is password-protected and cannot be processed.")

        num_pages = doc.page_count
        if num_pages <= 0:
            raise ValueError("PDF document contains zero pages.")

        doc_title = ((doc.metadata or {}).get("title") or "").strip() or None
        pages: list[dict[str, Any]] = []

        for page_idx in range(num_pages):
            page_number = page_idx + 1
            page = doc[page_idx]
            rect = page.rect

            raw_text, text_blocks, median_font = _extract_text_blocks_with_fonts(page)
            if not raw_text:
                raw_text = (page.get_text("text") or "").strip()

            image_bboxes, raw_image_count = _extract_meaningful_image_bboxes(page)
            try:
                drawing_count = len(page.get_drawings())
            except Exception:
                drawing_count = 0

            table_bboxes: list[list[float]] = []
            try:
                finder = find_page_tables(page)
                for tbl in finder.tables:
                    if tbl.bbox:
                        table_bboxes.append([round(float(v), 2) for v in tbl.bbox])
            except Exception as err:
                logger.debug(f"[PdfParser] Table detection hint failed on page {page_number}: {err}")

            char_count = len(raw_text)
            is_low_text = char_count < 80
            is_blank = char_count == 0 and raw_image_count == 0 and drawing_count == 0 and len(table_bboxes) == 0
            is_scanned_candidate = is_low_text and (raw_image_count > 0 or drawing_count > 0)

            has_text = (char_count > 0) or is_scanned_candidate
            has_tables = (len(table_bboxes) > 0) or is_scanned_candidate
            # Only dispatch chart/image Vision analysis when visual signals exist
            has_charts = (not is_blank) and (drawing_count >= 8 or len(image_bboxes) > 0)
            has_images = (not is_blank) and (len(image_bboxes) > 0 or drawing_count >= 12)

            pages.append(
                {
                    "page_number": page_number,
                    "width": round(float(rect.width), 2),
                    "height": round(float(rect.height), 2),
                    "char_count": char_count,
                    "raw_text": raw_text,
                    "text_blocks": text_blocks,
                    "median_font_size": median_font,
                    "image_bboxes": image_bboxes,
                    "raw_image_count": raw_image_count,
                    "table_bboxes": table_bboxes,
                    "table_count_hint": len(table_bboxes),
                    "drawing_count": drawing_count,
                    "is_low_text": is_low_text,
                    "is_scanned_candidate": is_scanned_candidate,
                    "is_blank": is_blank,
                    "has_text": has_text,
                    "has_tables": has_tables,
                    "has_charts": has_charts,
                    "has_images": has_images,
                    "rendered_image_path": None,
                    "s3_key": None,
                }
            )

        return {
            "num_pages": num_pages,
            "doc_title": doc_title,
            "pages": pages,
        }
    finally:
        doc.close()


def _render_single_page_sync(
    doc: fitz.Document,
    page_number: int,
    out_path: str,
    target_dpi: int,
    max_dim: int,
) -> str:
    page = doc[page_number - 1]
    rect = page.rect
    max_pt = max(rect.width, rect.height, 1.0)
    # Clamp effective DPI so rendered image stays within max_dim pixels
    max_allowed_dpi = int((max_dim * 72.0) / max_pt)
    effective_dpi = max(72, min(target_dpi, max_allowed_dpi))
    pix = page.get_pixmap(dpi=effective_dpi, alpha=False)
    pix.save(out_path)
    return out_path


async def render_and_upload_pages(
    file_id: str,
    pdf_path: str,
    pages: list[dict[str, Any]],
    temp_dir: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Render PDF pages into PNG images on disk and upload them to S3 using deterministic keys.
    Returns updated page dicts (with rendered_image_path and s3_key) and list of uploaded S3 keys.
    """
    settings = get_settings()
    target_dpi = settings.pdf_render_dpi
    max_dim = settings.max_image_dimension
    semaphore = asyncio.Semaphore(max(1, settings.ingestion_max_concurrency))

    render_dir = Path(temp_dir) / "pages"
    render_dir.mkdir(parents=True, exist_ok=True)

    def _render_all() -> list[str]:
        doc = fitz.open(pdf_path)
        rendered_paths: list[str] = []
        try:
            for p in pages:
                page_num = p["page_number"]
                out_path = str(render_dir / f"page-{page_num}.png")
                _render_single_page_sync(doc, page_num, out_path, target_dpi, max_dim)
                p["rendered_image_path"] = out_path
                rendered_paths.append(out_path)
            return rendered_paths
        finally:
            doc.close()

    await asyncio.to_thread(_render_all)

    uploaded_keys: list[str] = []

    async def _upload_one(page_info: dict[str, Any]) -> None:
        page_num = page_info["page_number"]
        local_path = page_info.get("rendered_image_path")
        if not local_path or not os.path.exists(local_path):
            return
        s3_key = build_page_image_s3_key(file_id, page_num)
        async with semaphore:
            stored_key = await upload_file_path(s3_key=s3_key, file_path=local_path, content_type="image/png")
        if stored_key:
            page_info["s3_key"] = stored_key
            uploaded_keys.append(stored_key)

    await asyncio.gather(*(_upload_one(p) for p in pages))
    return pages, uploaded_keys
