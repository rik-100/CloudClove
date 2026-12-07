import asyncio
import logging
import os
from typing import Any

import pymupdf as fitz
from google.genai import types

from app.config import get_settings
from app.extractors.pdf_parser import find_page_tables
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)


def _clean_rows(raw_rows: list[list[str | None]]) -> tuple[list[str], list[list[str]]]:
    """Normalize raw table cells into headers + non-empty body rows."""
    cleaned_rows: list[list[str]] = []
    max_cols = 0

    for row in raw_rows or []:
        cells = [(cell or "").replace("\n", " ").strip() for cell in row]
        if any(cells):
            cleaned_rows.append(cells)
            max_cols = max(max_cols, len(cells))

    if not cleaned_rows or max_cols == 0:
        return [], []

    normalized = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
    headers = normalized[0]
    body = normalized[1:]
    return headers, body


def _rows_to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    if not headers:
        return ""
    col_count = len(headers)
    header_line = "| " + " | ".join(headers) + " |"
    sep_line = "| " + " | ".join(["---"] * col_count) + " |"
    body_lines = ["| " + " | ".join((r + [""] * col_count)[:col_count]) + " |" for r in rows]
    return "\n".join([header_line, sep_line, *body_lines])


def _table_to_searchable_text(
    title: str,
    page_number: int,
    headers: list[str],
    rows: list[list[str]],
    markdown: str,
) -> str:
    """Produce a structured Markdown + row-column natural representation for embedding & FTS."""
    parts = [f"{title} (Page {page_number}):"]
    if headers and any(headers):
        parts.append("Columns: " + ", ".join(h for h in headers if h))
    if markdown:
        parts.append(markdown)
    # Add compact row-key-value lines for accurate semantic/keyword matching on larger tables
    if headers and rows:
        row_summaries: list[str] = []
        for idx, row in enumerate(rows[:25], start=1):
            pairs = [
                f"{headers[c] or f'Col {c + 1}'}: {row[c]}"
                for c in range(min(len(headers), len(row)))
                if row[c]
            ]
            if pairs:
                row_summaries.append(f"Row {idx} - " + "; ".join(pairs))
        if row_summaries:
            parts.append("Key Entries:\n" + "\n".join(row_summaries))
    return "\n".join(parts).strip()


def _extract_native_tables_sync(pdf_path: str, page_numbers: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Extract structural tables using PyMuPDF find_tables() across requested pages."""
    tables_by_page: dict[int, list[dict[str, Any]]] = {p: [] for p in page_numbers}
    doc = fitz.open(pdf_path)
    try:
        for page_num in sorted(set(page_numbers)):
            if page_num < 1 or page_num > doc.page_count:
                continue
            page = doc[page_num - 1]
            try:
                finder = find_page_tables(page)
                for t_idx, tbl in enumerate(finder.tables):
                    raw_rows = tbl.extract()
                    headers, body = _clean_rows(raw_rows)
                    if not headers or (not body and len(headers) < 2):
                        continue
                    # Reject degenerate 1-column text blocks misdetected as tables
                    if len(headers) == 1 and len(body) <= 1:
                        continue
                    bbox = [round(float(v), 2) for v in tbl.bbox] if tbl.bbox else None
                    tables_by_page[page_num].append(
                        {
                            "table_index": t_idx + 1,
                            "headers": headers,
                            "rows": body,
                            "bbox": bbox,
                            "page_height": float(page.rect.height),
                        }
                    )
            except Exception as err:
                logger.debug(f"[TableExtractor] PyMuPDF find_tables failed on page {page_num}: {err}")
        return tables_by_page
    finally:
        doc.close()


def _annotate_multipage_continuations(tables_by_page: dict[int, list[dict[str, Any]]]) -> None:
    """
    Detect multi-page tables and propagate column headers onto continued segments
    so every chunk remains independently searchable.
    """
    sorted_pages = sorted(tables_by_page.keys())
    for idx in range(len(sorted_pages) - 1):
        p_curr = sorted_pages[idx]
        p_next = sorted_pages[idx + 1]
        if p_next != p_curr + 1:
            continue
        curr_tables = tables_by_page.get(p_curr) or []
        next_tables = tables_by_page.get(p_next) or []
        if not curr_tables or not next_tables:
            continue

        last_tbl = curr_tables[-1]
        first_next = next_tables[0]
        same_cols = len(last_tbl["headers"]) == len(first_next["headers"]) and len(last_tbl["headers"]) >= 2
        near_top = bool(first_next.get("bbox") and first_next["bbox"][1] < first_next.get("page_height", 800) * 0.25)

        if same_cols and near_top:
            # If the first row of the next page is actually data rather than repeated header
            if first_next["headers"] != last_tbl["headers"]:
                first_next["rows"] = [first_next["headers"], *first_next["rows"]]
                first_next["headers"] = list(last_tbl["headers"])
            first_next["continued_from_page"] = p_curr
            last_tbl["continued_on_page"] = p_next


async def _extract_tables_with_vision(page_info: dict[str, Any]) -> list[dict[str, Any]]:
    """Gemini Vision fallback for visually complex or scanned tables."""
    settings = get_settings()
    img_path = page_info.get("rendered_image_path")
    if (
        not settings.enable_vision_analysis
        or not settings.get_google_api_key()
        or not img_path
        or not os.path.exists(img_path)
    ):
        return []

    with open(img_path, "rb") as f:
        page_png = f.read()

    page_num = page_info["page_number"]
    prompt = (
        f"Inspect page {page_num} for structured data tables (including scanned or borderless tables). "
        "Do NOT include prose paragraphs or charts. "
        "Return strictly valid JSON: "
        '{"tables": [{"title": string, "headers": [string, ...], "rows": [[string, ...], ...]}]}. '
        "Preserve exact cell values, headers, and row-column alignment. Return empty array if no tables exist."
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
        operation=f"vision_tables_page_{page_num}",
    )
    payload = extract_json_payload(response.text or "{}")
    if not isinstance(payload, dict):
        return []
    return list(payload.get("tables") or [])


async def extract_tables_from_pages(
    file_id: str,
    file_name: str,
    doc_title: str | None,
    num_pages: int,
    pdf_path: str,
    pages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract structured tables via PyMuPDF with multi-page header propagation and Gemini Vision fallback."""
    settings = get_settings()
    semaphore = asyncio.Semaphore(max(1, settings.ingestion_max_concurrency))
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    non_blank_pages = [p for p in pages if not p.get("is_blank")]
    if not non_blank_pages:
        return results, errors

    page_map = {int(p["page_number"]): p for p in non_blank_pages}
    page_numbers = list(page_map.keys())

    # 1. PyMuPDF structural table extraction
    try:
        tables_by_page = await asyncio.to_thread(_extract_native_tables_sync, pdf_path, page_numbers)
        _annotate_multipage_continuations(tables_by_page)
    except Exception as err:
        logger.warning(f"[TableExtractor] Native table extraction failed: {err}")
        tables_by_page = {p: [] for p in page_numbers}
        errors.append(
            {
                "page_number": None,
                "modality": "table",
                "branch": "extract_tables",
                "error": str(err),
                "critical": False,
            }
        )

    for page_num, tbl_list in tables_by_page.items():
        page_info = page_map[page_num]
        s3_key = page_info.get("s3_key")
        for tbl in tbl_list:
            headers = tbl["headers"]
            rows = tbl["rows"]
            markdown = _rows_to_markdown(headers, rows)
            if not markdown:
                continue
            title = f"Table {tbl['table_index']}"
            if tbl.get("continued_from_page"):
                title += f" (continued from Page {tbl['continued_from_page']})"

            content = _table_to_searchable_text(
                title=title,
                page_number=page_num,
                headers=headers,
                rows=rows,
                markdown=markdown,
            )
            results.append(
                {
                    "file_id": file_id,
                    "page_number": page_num,
                    "modality": "table",
                    "content": content,
                    "bbox": tbl.get("bbox"),
                    "s3_key": s3_key,
                    "extraction_source": "pymupdf_table",
                    "metadata": {
                        "fileName": file_name,
                        "title": doc_title,
                        "numPages": num_pages,
                        "pageNumber": page_num,
                        "modality": "table",
                        "tableIndex": tbl["table_index"],
                        "bbox": tbl.get("bbox"),
                        "continuedFromPage": tbl.get("continued_from_page"),
                        "continuedOnPage": tbl.get("continued_on_page"),
                        "structuredTable": {
                            "headers": headers,
                            "rows": rows,
                            "rowCount": len(rows),
                            "colCount": len(headers),
                            "markdown": markdown,
                        },
                        "s3Key": s3_key,
                        "charCount": len(content),
                    },
                }
            )

    # 2. Gemini Vision fallback for scanned pages or table-hint pages where native extraction found nothing
    fallback_pages = [
        p
        for p in non_blank_pages
        if not tables_by_page.get(int(p["page_number"]))
        and (p.get("is_scanned_candidate") or p.get("table_count_hint", 0) > 0)
        and settings.enable_vision_analysis
    ]

    async def _vision_one(page_info: dict[str, Any]) -> None:
        page_num = int(page_info["page_number"])
        s3_key = page_info.get("s3_key")
        try:
            async with semaphore:
                vision_tables = await _extract_tables_with_vision(page_info)
            for idx, vt in enumerate(vision_tables, start=1):
                raw_headers = [str(h or "").strip() for h in (vt.get("headers") or [])]
                raw_rows = [[str(c or "").strip() for c in r] for r in (vt.get("rows") or [])]
                if not raw_headers and raw_rows:
                    raw_headers, raw_rows = _clean_rows(raw_rows)
                if not raw_headers:
                    continue
                markdown = _rows_to_markdown(raw_headers, raw_rows)
                title = (vt.get("title") or f"Table {idx}").strip()
                content = _table_to_searchable_text(
                    title=title,
                    page_number=page_num,
                    headers=raw_headers,
                    rows=raw_rows,
                    markdown=markdown,
                )
                results.append(
                    {
                        "file_id": file_id,
                        "page_number": page_num,
                        "modality": "table",
                        "content": content,
                        "s3_key": s3_key,
                        "extraction_source": "gemini_vision_table",
                        "metadata": {
                            "fileName": file_name,
                            "title": doc_title,
                            "numPages": num_pages,
                            "pageNumber": page_num,
                            "modality": "table",
                            "tableIndex": idx,
                            "structuredTable": {
                                "headers": raw_headers,
                                "rows": raw_rows,
                                "rowCount": len(raw_rows),
                                "colCount": len(raw_headers),
                                "markdown": markdown,
                            },
                            "s3Key": s3_key,
                            "charCount": len(content),
                        },
                    }
                )
        except Exception as err:
            logger.warning(f"[TableExtractor] Vision table fallback failed on page {page_num}: {err}")
            errors.append(
                {
                    "page_number": page_num,
                    "modality": "table",
                    "branch": "extract_tables",
                    "error": str(err),
                    "critical": False,
                }
            )

    if fallback_pages:
        await asyncio.gather(*(_vision_one(p) for p in fallback_pages))

    return results, errors
