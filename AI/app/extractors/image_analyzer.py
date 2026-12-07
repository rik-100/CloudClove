import asyncio
import logging
import os
from typing import Any

from google.genai import types

from app.config import get_settings
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)


def _format_image_description(item: dict[str, Any], page_number: int, idx: int) -> str:
    title = str(item.get("title") or f"Visual Figure {idx}").strip()
    img_type = str(item.get("image_type") or "diagram").strip()
    description = str(item.get("description") or "").strip()
    purpose = str(item.get("purpose") or "").strip()
    components = item.get("objects_and_components") or []
    labels = item.get("labels_and_annotations") or []
    relationships = item.get("relationships") or []
    flows = item.get("process_flows") or []
    dependencies = item.get("dependencies") or []
    key_info = item.get("key_information") or []

    lines = [f"Image/Diagram: {title} (Page {page_number}, Type: {img_type})"]
    if description:
        lines.append(f"Description: {description}")
    if purpose:
        lines.append(f"Purpose: {purpose}")

    for label, values in (
        ("Components", components),
        ("Labels & Annotations", labels),
        ("Relationships", relationships),
        ("Process Flows", flows),
        ("Dependencies", dependencies),
        ("Key Information", key_info),
    ):
        if values:
            if isinstance(values, list):
                joined = "; ".join(str(v).strip() for v in values if str(v).strip())
            else:
                joined = str(values).strip()
            if joined:
                lines.append(f"{label}: {joined}")

    return "\n".join(lines).strip()


async def _analyze_page_images(page_info: dict[str, Any]) -> list[dict[str, Any]]:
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
        f"Analyze meaningful visual figures, diagrams, flowcharts, architecture schematics, illustrations, or informative photos on page {page_num}. "
        "SKIP charts/graphs (those are analyzed separately), plain tables, and purely decorative elements (company logos, page borders, dividers, watermarks, background flourishes).\n"
        "Return strictly valid JSON:\n"
        "{\n"
        '  "images": [\n'
        "    {\n"
        '      "title": "string",\n'
        '      "image_type": "diagram | flowchart | architecture | illustration | photo",\n'
        '      "is_decorative": false,\n'
        '      "description": "string",\n'
        '      "purpose": "string",\n'
        '      "objects_and_components": ["string"],\n'
        '      "labels_and_annotations": ["string"],\n'
        '      "relationships": ["string"],\n'
        '      "process_flows": ["string"],\n'
        '      "dependencies": ["string"],\n'
        '      "key_information": ["string"]\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "If no meaningful non-chart images/diagrams appear on this page, return {\"images\": []}."
    )

    response = await generate_content_with_retry(
        model_name=settings.vision_model or settings.llm_model,
        contents=[
            types.Part.from_bytes(data=page_png, mime_type="image/png"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
        ),
        operation=f"analyze_images_page_{page_num}",
    )
    payload = extract_json_payload(response.text or "{}")
    if not isinstance(payload, dict):
        return []
    return list(payload.get("images") or [])


async def analyze_images_on_pages(
    file_id: str,
    file_name: str,
    doc_title: str | None,
    num_pages: int,
    pages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Use Gemini Vision concurrently (bounded) to describe meaningful images and diagrams."""
    settings = get_settings()
    if not settings.enable_vision_analysis:
        return [], []

    semaphore = asyncio.Semaphore(max(1, settings.ingestion_max_concurrency))
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    async def _process_page(page_info: dict[str, Any]) -> None:
        page_num = int(page_info["page_number"])
        s3_key = page_info.get("s3_key")
        try:
            async with semaphore:
                images = await _analyze_page_images(page_info)
            for idx, item in enumerate(images, start=1):
                if not isinstance(item, dict) or item.get("is_decorative") is True:
                    continue
                content = _format_image_description(item, page_num, idx)
                if len(content) < 25:
                    continue
                results.append(
                    {
                        "file_id": file_id,
                        "page_number": page_num,
                        "modality": "image",
                        "content": content,
                        "bbox": (page_info.get("image_bboxes") or [None])[0],
                        "s3_key": s3_key,
                        "extraction_source": "gemini_vision_image",
                        "metadata": {
                            "fileName": file_name,
                            "title": doc_title,
                            "numPages": num_pages,
                            "pageNumber": page_num,
                            "modality": "image",
                            "imageIndex": idx,
                            "imageData": item,
                            "imageBboxes": page_info.get("image_bboxes") or [],
                            "s3Key": s3_key,
                            "charCount": len(content),
                        },
                    }
                )
        except Exception as err:
            logger.warning(f"[ImageAnalyzer] Image analysis failed on page {page_num}: {err}")
            errors.append(
                {
                    "page_number": page_num,
                    "modality": "image",
                    "branch": "analyze_images",
                    "error": str(err),
                    "critical": False,
                }
            )

    await asyncio.gather(*(_process_page(p) for p in pages))
    return results, errors
