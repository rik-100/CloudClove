import os
import sys
import uuid
from pathlib import Path

import pymupdf as fitz
import pytest

# Ensure AI/ is importable as root package
AI_ROOT = Path(__file__).resolve().parent.parent
if str(AI_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_ROOT))

os.environ.setdefault("GOOGLE_API_KEY", "test-google-key")
os.environ.setdefault("AI_SERVICE_API_KEY", "test-internal-key")
os.environ.setdefault("AWS_S3_BUCKET", "test-bucket")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test-access")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test-secret")
os.environ.setdefault("EMBEDDING_DIMENSION", "768")


def _draw_table_on_page(page: fitz.Page, top_y: float = 120.0) -> None:
    """Draw a real gridded table so PyMuPDF find_tables() detects it natively."""
    rows = [
        ["Quarter", "Revenue ($M)", "Growth (%)"],
        ["Q1 2025", "10.5", "12%"],
        ["Q2 2025", "12.0", "14%"],
    ]
    x0, row_h, col_w = 60.0, 26.0, 140.0
    num_rows = len(rows)
    num_cols = len(rows[0])

    # Outer & inner grid lines
    for r in range(num_rows + 1):
        y = top_y + r * row_h
        page.draw_line((x0, y), (x0 + num_cols * col_w, y))
    for c in range(num_cols + 1):
        x = x0 + c * col_w
        page.draw_line((x, top_y), (x, top_y + num_rows * row_h))

    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            page.insert_text((x0 + c * col_w + 8, top_y + r * row_h + 17), cell, fontsize=10)


def _draw_chart_on_page(page: fitz.Page) -> None:
    """Draw vector bar chart (>= 8 drawings) so content detection flags has_charts."""
    page.insert_text((60, 80), "Annual Revenue Chart (2023-2025)", fontsize=14)
    # Axes + bars (>= 8 vector drawings)
    page.draw_line((70, 300), (350, 300))
    page.draw_line((70, 120), (70, 300))
    for idx, (label, height) in enumerate([("2023", 60), ("2024", 100), ("2025", 140)]):
        bx = 100 + idx * 70
        page.draw_rect(fitz.Rect(bx, 300 - height, bx + 40, 300), fill=(0.2, 0.4, 0.8))
        page.insert_text((bx + 5, 315), label, fontsize=10)
    # Extra tick marks to ensure drawing_count >= 8
    for y in (150, 200, 250):
        page.draw_line((65, y), (70, y))
        page.draw_line((70, y), (350, y))


def _make_sample_png_bytes(width: int = 180, height: int = 120) -> bytes:
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width, height), False)
    pix.set_rect(pix.irect, (40, 110, 200))
    return pix.tobytes("png")


def build_pdf_bytes(mode: str) -> bytes:
    """Generate real PDF bytes for each required test modality scenario."""
    doc = fitz.open()
    try:
        if mode == "text_only":
            p = doc.new_page()
            p.insert_text((60, 60), "1. Executive Overview", fontsize=16)
            p.insert_text(
                (60, 100),
                "Drivea is a cloud storage platform with integrated multimodal document intelligence. "
                "Total revenue in 2025 reached 12 million USD with strong enterprise adoption.",
                fontsize=11,
            )
        elif mode == "text_and_table":
            p = doc.new_page()
            p.insert_text((60, 60), "Financial Summary", fontsize=16)
            p.insert_text((60, 90), "Below is the quarterly financial performance summary.", fontsize=11)
            _draw_table_on_page(p, top_y=120.0)
        elif mode == "chart":
            p = doc.new_page()
            _draw_chart_on_page(p)
        elif mode == "image_diagram":
            p = doc.new_page()
            p.insert_text((60, 60), "System Architecture Diagram", fontsize=14)
            img_bytes = _make_sample_png_bytes()
            p.insert_image(fitz.Rect(60, 90, 260, 220), stream=img_bytes)
        elif mode == "all_modalities":
            p1 = doc.new_page()
            p1.insert_text((60, 60), "1. Overview", fontsize=16)
            p1.insert_text((60, 100), "Annual report discussing revenue, growth, and system architecture.", fontsize=11)
            _draw_table_on_page(p1, top_y=140.0)

            p2 = doc.new_page()
            _draw_chart_on_page(p2)

            p3 = doc.new_page()
            p3.insert_text((60, 60), "Architecture Overview", fontsize=14)
            p3.insert_image(fitz.Rect(60, 90, 280, 230), stream=_make_sample_png_bytes())
        elif mode == "scanned":
            p = doc.new_page()
            # Image-only page with zero native PDF text
            p.insert_image(fitz.Rect(40, 40, 500, 700), stream=_make_sample_png_bytes(400, 500))
        elif mode == "empty_pages":
            doc.new_page()  # Completely blank page 1
            p2 = doc.new_page()
            p2.insert_text((60, 80), "Non-empty content on page 2.", fontsize=11)
        elif mode == "all_empty":
            doc.new_page()
            doc.new_page()
        else:
            raise ValueError(f"Unknown PDF mode: {mode}")

        return doc.tobytes()
    finally:
        doc.close()


def new_uuid() -> str:
    return str(uuid.uuid4())
