import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import build_pdf_bytes, new_uuid


class FakeCursor:
    def __init__(self, db_state: dict):
        self.db_state = db_state
        self._fetchone = None
        self._fetchall = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, sql: str, params=()):
        norm = " ".join(sql.split()).lower()
        if norm.startswith("select count(*)::int from document_chunks"):
            file_id = params[0]
            cnt = len(self.db_state["chunks"].get(file_id, []))
            self._fetchone = (cnt,)
        elif "from document_index_status" in norm and norm.startswith("select"):
            file_id = params[0]
            row = self.db_state["statuses"].get(file_id)
            self._fetchone = row
        elif norm.startswith("insert into document_index_status"):
            file_id = params[0]
            status_val = params[1]
            num_pages = params[2]
            chunk_count = params[3]
            modality_counts = json.loads(params[4])
            error_message = params[6]
            updated_at = params[9]
            self.db_state["statuses"][file_id] = (
                status_val,
                num_pages,
                chunk_count,
                modality_counts,
                error_message,
                updated_at,
            )
        elif norm.startswith("delete from document_chunks"):
            file_id = params[0]
            self.db_state["staged_deletes"].add(file_id)

    async def executemany(self, sql: str, rows: list):
        for r in rows:
            file_id = r[1]
            self.db_state["staged_inserts"].setdefault(file_id, []).append(
                {
                    "id": r[0],
                    "file_id": r[1],
                    "chunk_index": r[2],
                    "page_number": r[3],
                    "modality": r[4],
                    "content": r[5],
                    "s3_key": r[6],
                    "embedding": r[7],
                    "metadata": json.loads(r[8]),
                }
            )

    async def fetchone(self):
        return self._fetchone

    async def fetchall(self):
        return self._fetchall


class FakeTransaction:
    def __init__(self, db_state: dict):
        self.db_state = db_state

    async def __aenter__(self):
        self.db_state["staged_deletes"] = set()
        self.db_state["staged_inserts"] = {}
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if exc_type is None:
            for fid in self.db_state["staged_deletes"]:
                self.db_state["chunks"][fid] = []
            for fid, items in self.db_state["staged_inserts"].items():
                self.db_state["chunks"][fid] = items
        self.db_state["staged_deletes"] = set()
        self.db_state["staged_inserts"] = {}
        return False


class FakeConnection:
    def __init__(self, db_state: dict):
        self.db_state = db_state

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def cursor(self):
        return FakeCursor(self.db_state)

    def transaction(self):
        return FakeTransaction(self.db_state)

    async def commit(self):
        return None


class FakePool:
    def __init__(self, db_state: dict):
        self.db_state = db_state

    def connection(self):
        return FakeConnection(self.db_state)


def _new_db_state() -> dict:
    return {
        "chunks": {},
        "statuses": {},
        "staged_deletes": set(),
        "staged_inserts": {},
    }


def _make_mock_embed_fn():
    async def _embed(*, contents, model_name, output_dimensionality, operation="embed_content"):
        items = contents if isinstance(contents, list) else [contents]
        embs = [SimpleNamespace(values=[0.01] * output_dimensionality) for _ in items]
        return SimpleNamespace(embeddings=embs)

    return _embed


def _patch_ingestion_env(db_state: dict, pdf_bytes: bytes, vision_handler=None, s3_store: dict | None = None):
    s3_assets = s3_store if s3_store is not None else {}

    async def _fake_download(file_url: str, dest_path: str) -> int:
        with open(dest_path, "wb") as f:
            f.write(pdf_bytes)
        return len(pdf_bytes)

    async def _fake_upload(s3_key: str, file_path: str, content_type: str = "image/png"):
        with open(file_path, "rb") as f:
            s3_assets[s3_key] = f.read()
        return s3_key

    async def _fake_cleanup(file_id: str, keep_keys):
        keep = set(keep_keys)
        to_del = [k for k in s3_assets if f"/{file_id}/" in k and k not in keep]
        for k in to_del:
            del s3_assets[k]
        return len(to_del)

    async def _default_vision(*, contents, model_name, config=None, operation="vision", fallback_models=None):
        if "analyze_charts" in operation:
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "charts": [
                            {
                                "title": "Annual Revenue Chart",
                                "chart_type": "bar",
                                "x_axis": {"label": "Year", "unit": "year", "details": "2023-2025"},
                                "y_axis": {"label": "Revenue", "unit": "USD Millions", "details": "0-15"},
                                "legend": ["Revenue"],
                                "important_values": ["2023: ~6M", "2024: ~10M", "2025: ~14M"],
                                "data_trends": ["Consistent upward growth from 2023 to 2025"],
                                "comparisons": ["2025 is higher than 2024 and 2023"],
                                "relationships": ["Revenue increases each year"],
                                "observations": ["Strongest growth in 2025"],
                                "uncertainties": "Exact bar heights are read visually",
                            }
                        ]
                    }
                )
            )
        if "analyze_images" in operation:
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "images": [
                            {
                                "title": "System Architecture Diagram",
                                "image_type": "architecture",
                                "is_decorative": False,
                                "description": "Three-tier Drivea architecture connecting Next.js, Express, and FastAPI.",
                                "purpose": "Show service boundaries",
                                "objects_and_components": ["Client", "Express API", "FastAPI AI"],
                                "labels_and_annotations": ["x-api-key", "pgvector", "S3"],
                                "relationships": ["Express proxies requests to FastAPI"],
                                "process_flows": ["Upload -> Ingest -> Retrieve -> Generate"],
                                "dependencies": ["PostgreSQL", "S3"],
                                "key_information": ["Shared Postgres and S3"],
                            },
                            {
                                "title": "Corner Logo",
                                "image_type": "illustration",
                                "is_decorative": True,
                                "description": "Small decorative logo",
                            },
                        ]
                    }
                )
            )
        if "ocr_page" in operation:
            return SimpleNamespace(
                text=json.dumps({"text": "Scanned contract agreement effective January 2025 between Drivea and Acme."})
            )
        if "vision_tables" in operation:
            return SimpleNamespace(text=json.dumps({"tables": []}))
        return SimpleNamespace(text="{}")

    vision_mock = AsyncMock(side_effect=vision_handler or _default_vision)
    pool = FakePool(db_state)

    return (
        patch("app.graphs.ingestion_graph.get_pool", return_value=pool),
        patch("app.services.index_status_service.get_pool", return_value=pool),
        patch("app.graphs.ingestion_graph.download_pdf_to_file", side_effect=_fake_download),
        patch("app.extractors.pdf_parser.upload_file_path", side_effect=_fake_upload),
        patch("app.graphs.ingestion_graph.cleanup_obsolete_file_assets", side_effect=_fake_cleanup),
        patch("app.services.embedding_service.embed_content_with_retry", side_effect=_make_mock_embed_fn()),
        patch("app.extractors.chart_analyzer.generate_content_with_retry", vision_mock),
        patch("app.extractors.image_analyzer.generate_content_with_retry", vision_mock),
        patch("app.extractors.text_extractor.generate_content_with_retry", vision_mock),
        patch("app.extractors.table_extractor.generate_content_with_retry", vision_mock),
        vision_mock,
    )


@pytest.mark.asyncio
async def test_1_text_only_pdf_skips_unnecessary_vision():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("text_only"))
    vision_mock = patches[-1]

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="text_only.pdf",
            file_url="https://example.com/text.pdf",
        )

    assert res["success"] is True
    assert res["chunkCount"] >= 1
    assert res["modalityCounts"]["text"] >= 1
    assert res["modalityCounts"]["chart"] == 0
    assert res["modalityCounts"]["image"] == 0
    assert vision_mock.await_count == 0
    stored = db_state["chunks"][file_id]
    assert all(len(c["embedding"].to_list()) == 768 for c in stored)


@pytest.mark.asyncio
async def test_2_text_and_table_pdf_extracts_structured_table():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("text_and_table"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="financials.pdf",
            file_url="https://example.com/financials.pdf",
        )

    assert res["modalityCounts"]["text"] >= 1
    assert res["modalityCounts"]["table"] >= 1
    table_chunks = [c for c in db_state["chunks"][file_id] if c["modality"] == "table"]
    assert len(table_chunks) >= 1
    structured = table_chunks[0]["metadata"]["structuredTable"]
    assert structured["headers"] == ["Quarter", "Revenue ($M)", "Growth (%)"]
    assert ["Q1 2025", "10.5", "12%"] in structured["rows"]
    assert "parent_id" not in table_chunks[0]["metadata"]


@pytest.mark.asyncio
async def test_3_chart_pdf_analyzes_chart_and_embeds_text():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("chart"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="chart.pdf",
            file_url="https://example.com/chart.pdf",
        )

    assert res["modalityCounts"]["chart"] == 1
    chart_chunk = [c for c in db_state["chunks"][file_id] if c["modality"] == "chart"][0]
    assert "Annual Revenue Chart" in chart_chunk["content"]
    assert chart_chunk["s3_key"].endswith("page-1.png")
    assert chart_chunk["metadata"]["chartData"]["chart_type"] == "bar"


@pytest.mark.asyncio
async def test_4_image_diagram_pdf_filters_decorative_images():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("image_diagram"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="diagram.pdf",
            file_url="https://example.com/diagram.pdf",
        )

    assert res["modalityCounts"]["image"] == 1
    image_chunks = [c for c in db_state["chunks"][file_id] if c["modality"] == "image"]
    assert len(image_chunks) == 1
    assert "System Architecture Diagram" in image_chunks[0]["content"]
    assert "Corner Logo" not in image_chunks[0]["content"]


@pytest.mark.asyncio
async def test_5_all_modalities_pdf_parallel_send_and_normalization():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    s3_store = {}
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("all_modalities"), s3_store=s3_store)

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="all.pdf",
            file_url="https://example.com/all.pdf",
        )

    assert res["numPages"] == 3
    assert res["modalityCounts"]["text"] >= 1
    assert res["modalityCounts"]["table"] >= 1
    assert res["modalityCounts"]["chart"] >= 1
    assert res["modalityCounts"]["image"] >= 1
    assert len(s3_store) == 3
    stored = db_state["chunks"][file_id]
    assert [c["chunk_index"] for c in stored] == list(range(len(stored)))
    assert len({c["id"] for c in stored}) == len(stored)


@pytest.mark.asyncio
async def test_6_scanned_pdf_uses_ocr_fallback():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("scanned"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="scanned.pdf",
            file_url="https://example.com/scanned.pdf",
        )

    assert res["modalityCounts"]["text"] >= 1
    ocr_chunks = [c for c in db_state["chunks"][file_id] if c["metadata"].get("ocr") is True]
    assert len(ocr_chunks) >= 1
    assert "Scanned contract agreement" in ocr_chunks[0]["content"]


@pytest.mark.asyncio
async def test_7_empty_pages_handled_cleanly():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("empty_pages"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="with_blank.pdf",
            file_url="https://example.com/with_blank.pdf",
        )

    assert res["numPages"] == 2
    assert res["chunkCount"] == 1
    assert db_state["chunks"][file_id][0]["page_number"] == 2

    # All-empty PDF raises clean ValueError and marks status failed
    empty_id = new_uuid()
    patches2 = _patch_ingestion_env(db_state, build_pdf_bytes("all_empty"))
    with patches2[0], patches2[1], patches2[2], patches2[3], patches2[4], patches2[5], patches2[6], patches2[7], patches2[8], patches2[9]:
        with pytest.raises(ValueError, match="No extractable"):
            await run_ingestion_pipeline(file_id=empty_id, file_name="blank.pdf", file_url="https://example.com/blank.pdf")
    assert db_state["statuses"][empty_id][0] == "failed"


@pytest.mark.asyncio
async def test_8_duplicate_ingestion_skips_reprocessing():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("text_only"))

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        first = await run_ingestion_pipeline(file_id=file_id, file_name="doc.pdf", file_url="https://example.com/doc.pdf")
        assert first["alreadyIndexed"] is False

        # Second call without forceReindex must skip download
        with patch("app.graphs.ingestion_graph.download_pdf_to_file", side_effect=AssertionError("Should not download")):
            second = await run_ingestion_pipeline(file_id=file_id, file_name="doc.pdf", file_url="https://example.com/doc.pdf")
        assert second["alreadyIndexed"] is True
        assert second["chunkCount"] == first["chunkCount"]


@pytest.mark.asyncio
async def test_9_forced_reindexing_replaces_chunks_and_cleans_obsolete_s3():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    db_state = _new_db_state()
    file_id = new_uuid()
    s3_store = {f"ai-assets/{file_id}/page-99/page-99.png": b"stale-image"}
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("text_only"), s3_store=s3_store)

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        await run_ingestion_pipeline(file_id=file_id, file_name="doc.pdf", file_url="https://example.com/doc.pdf")

        # Now force reindex with a 2-page PDF
        patches2 = _patch_ingestion_env(db_state, build_pdf_bytes("text_and_table"), s3_store=s3_store)
        with patches2[2], patches2[3], patches2[4], patches2[5], patches2[6], patches2[7], patches2[8], patches2[9]:
            reindexed = await run_ingestion_pipeline(
                file_id=file_id,
                file_name="doc.pdf",
                file_url="https://example.com/doc.pdf",
                force_reindex=True,
            )

    assert reindexed["alreadyIndexed"] is False
    assert reindexed["modalityCounts"]["table"] >= 1
    assert f"ai-assets/{file_id}/page-99/page-99.png" not in s3_store


@pytest.mark.asyncio
async def test_10_partial_gemini_failure_preserves_other_modalities():
    from app.graphs.ingestion_graph import run_ingestion_pipeline

    async def _failing_chart_vision(*, contents, model_name, config=None, operation="vision", fallback_models=None):
        if "analyze_charts" in operation:
            raise RuntimeError("Simulated Gemini Vision outage for charts")
        return SimpleNamespace(text=json.dumps({"images": [], "tables": [], "text": ""}))

    db_state = _new_db_state()
    file_id = new_uuid()
    patches = _patch_ingestion_env(db_state, build_pdf_bytes("all_modalities"), vision_handler=_failing_chart_vision)

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
        res = await run_ingestion_pipeline(
            file_id=file_id,
            file_name="all.pdf",
            file_url="https://example.com/all.pdf",
        )

    assert res["success"] is True
    assert res["modalityCounts"]["text"] >= 1
    assert res["modalityCounts"]["table"] >= 1
    assert len(res["extractionErrors"]) >= 1
    assert any(e["branch"] == "analyze_charts" for e in res["extractionErrors"])


@pytest.mark.asyncio
async def test_11_invalid_and_encrypted_pdf_and_reindex_rollback():
    import pymupdf
    from app.graphs.ingestion_graph import ingestion_graph, run_ingestion_pipeline

    expected_nodes = {
        "check_index",
        "download_and_parse_pdf",
        "render_pages_and_detect_content",
        "extract_text",
        "extract_tables",
        "analyze_charts",
        "analyze_images",
        "merge_extraction_results",
        "normalize_and_validate_chunks",
        "generate_embeddings",
        "store_document_chunks",
        "update_index_status",
    }
    assert expected_nodes.issubset(set(ingestion_graph.get_graph().nodes.keys()))

    db_state = _new_db_state()
    bad_id = new_uuid()
    patches_bad = _patch_ingestion_env(db_state, b"not-a-valid-pdf-payload")
    with patches_bad[0], patches_bad[1], patches_bad[2], patches_bad[3], patches_bad[4], patches_bad[5], patches_bad[6], patches_bad[7], patches_bad[8], patches_bad[9]:
        with pytest.raises(ValueError, match="Invalid or corrupted PDF"):
            await run_ingestion_pipeline(file_id=bad_id, file_name="bad.pdf", file_url="https://example.com/bad.pdf")
    assert db_state["statuses"][bad_id][0] == "failed"

    # Password-protected PDF
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 50), "Confidential")
    encrypted_bytes = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    doc.close()

    enc_id = new_uuid()
    patches_enc = _patch_ingestion_env(db_state, encrypted_bytes)
    with patches_enc[0], patches_enc[1], patches_enc[2], patches_enc[3], patches_enc[4], patches_enc[5], patches_enc[6], patches_enc[7], patches_enc[8], patches_enc[9]:
        with pytest.raises(ValueError, match="password-protected"):
            await run_ingestion_pipeline(file_id=enc_id, file_name="locked.pdf", file_url="https://example.com/locked.pdf")

    # Failed forced reindex preserves previously valid index
    valid_id = new_uuid()
    patches_ok = _patch_ingestion_env(db_state, build_pdf_bytes("text_only"))
    with patches_ok[0], patches_ok[1], patches_ok[2], patches_ok[3], patches_ok[4], patches_ok[5], patches_ok[6], patches_ok[7], patches_ok[8], patches_ok[9]:
        first = await run_ingestion_pipeline(file_id=valid_id, file_name="doc.pdf", file_url="https://example.com/doc.pdf")
    prev_chunks = list(db_state["chunks"][valid_id])

    with patches_ok[0], patches_ok[1], patches_ok[2], patches_ok[3], patches_ok[4], patches_ok[6], patches_ok[7], patches_ok[8], patches_ok[9]:
        with patch("app.services.embedding_service.embed_content_with_retry", side_effect=RuntimeError("Embedding outage")):
            with pytest.raises(RuntimeError, match="Embedding outage"):
                await run_ingestion_pipeline(
                    file_id=valid_id,
                    file_name="doc.pdf",
                    file_url="https://example.com/doc.pdf",
                    force_reindex=True,
                )

    assert db_state["chunks"][valid_id] == prev_chunks
    assert db_state["statuses"][valid_id][0] == "completed"
    assert first["chunkCount"] == len(db_state["chunks"][valid_id])
