import asyncio
import logging
import os
from typing import Any

from google.genai import types

from app.config import get_settings
from app.services.gemini_client import extract_json_payload, generate_content_with_retry

logger = logging.getLogger(__name__)


def _format_chart_description(chart: dict[str, Any], page_number: int, idx: int) -> str:
    title = str(chart.get("title") or f"Chart {idx}").strip()
    chart_type = str(chart.get("chart_type") or "chart").strip()
    x_axis = chart.get("x_axis") or {}
    y_axis = chart.get("y_axis") or {}
    legend = chart.get("legend") or []
    trends = chart.get("data_trends") or []
    comparisons = chart.get("comparisons") or []
    values = chart.get("important_values") or []
    relationships = chart.get("relationships") or []
    observations = chart.get("observations") or []
    uncertainties = str(chart.get("uncertainties") or "").strip()

    lines = [f"Chart: {title} (Page {page_number}, Type: {chart_type})"]

    if isinstance(x_axis, dict) and (x_axis.get("label") or x_axis.get("unit") or x_axis.get("details")):
        lines.append(
            f"X-Axis: {x_axis.get('label', 'unspecified')} "
            f"(unit: {x_axis.get('unit', 'none')}) {x_axis.get('details', '')}".strip()
        )
    elif isinstance(x_axis, str) and x_axis.strip():
        lines.append(f"X-Axis: {x_axis.strip()}")

    if isinstance(y_axis, dict) and (y_axis.get("label") or y_axis.get("unit") or y_axis.get("details")):
        lines.append(
            f"Y-Axis: {y_axis.get('label', 'unspecified')} "
            f"(unit: {y_axis.get('unit', 'none')}) {y_axis.get('details', '')}".strip()
        )
    elif isinstance(y_axis, str) and y_axis.strip():
        lines.append(f"Y-Axis: {y_axis.strip()}")

    if legend:
        if isinstance(legend, list):
            lines.append("Legend / Series: " + ", ".join(str(x) for x in legend if x))
        else:
            lines.append(f"Legend / Series: {legend}")

    for label, items in (
        ("Key Values", values),
        ("Data Trends", trends),
        ("Comparisons", comparisons),
        ("Variable Relationships", relationships),
        ("Observations", observations),
    ):
        if items:
            if isinstance(items, list):
                joined = "; ".join(str(item).strip() for item in items if str(item).strip())
            else:
                joined = str(items).strip()
            if joined:
                lines.append(f"{label}: {joined}")

    if uncertainties:
        lines.append(f"Interpretation Caveats: {uncertainties}")

    return "\n".join(lines).strip()


async def _analyze_page_charts(page_info: dict[str, Any]) -> list[dict[str, Any]]:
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
        f"Analyze all charts and graphs (bar, line, pie, scatter, area, heatmap, etc.) on page {page_num}. "
        "Do NOT include plain tables, decorative icons, or non-chart diagrams.\n"
        "CRITICAL: Do NOT fabricate numerical values that cannot be reliably read from the chart. "
        "Where exact numbers are unclear, describe approximate ranges and note uncertainty in 'uncertainties'.\n"
        "Return strictly valid JSON:\n"
        "{\n"
        '  "charts": [\n'
        "    {\n"
        '      "title": "string",\n'
        '      "chart_type": "string",\n'
        '      "x_axis": {"label": "string", "unit": "string", "details": "string"},\n'
        '      "y_axis": {"label": "string", "unit": "string", "details": "string"},\n'
        '      "legend": ["string"],\n'
        '      "important_values": ["string"],\n'
        '      "data_trends": ["string"],\n'
        '      "comparisons": ["string"],\n'
        '      "relationships": ["string"],\n'
        '      "observations": ["string"],\n'
        '      "uncertainties": "string"\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "If there are no charts or graphs on this page, return {\"charts\": []}."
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
        operation=f"analyze_charts_page_{page_num}",
    )
    payload = extract_json_payload(response.text or "{}")
    if not isinstance(payload, dict):
        return []
    return list(payload.get("charts") or [])


async def analyze_charts_on_pages(
    file_id: str,
    file_name: str,
    doc_title: str | None,
    num_pages: int,
    pages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Use Gemini Vision concurrently (bounded) to analyze charts and graphs on candidate pages."""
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
                charts = await _analyze_page_charts(page_info)
            for idx, chart in enumerate(charts, start=1):
                if not isinstance(chart, dict):
                    continue
                content = _format_chart_description(chart, page_num, idx)
                if len(content) < 25:
                    continue
                results.append(
                    {
                        "file_id": file_id,
                        "page_number": page_num,
                        "modality": "chart",
                        "content": content,
                        "bbox": (page_info.get("image_bboxes") or [None])[0],
                        "s3_key": s3_key,
                        "extraction_source": "gemini_vision_chart",
                        "metadata": {
                            "fileName": file_name,
                            "title": doc_title,
                            "numPages": num_pages,
                            "pageNumber": page_num,
                            "modality": "chart",
                            "chartIndex": idx,
                            "chartData": chart,
                            "s3Key": s3_key,
                            "charCount": len(content),
                        },
                    }
                )
        except Exception as err:
            logger.warning(f"[ChartAnalyzer] Chart analysis failed on page {page_num}: {err}")
            errors.append(
                {
                    "page_number": page_num,
                    "modality": "chart",
                    "branch": "analyze_charts",
                    "error": str(err),
                    "critical": False,
                }
            )

    await asyncio.gather(*(_process_page(p) for p in pages))
    return results, errors
