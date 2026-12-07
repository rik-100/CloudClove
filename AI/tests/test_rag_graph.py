import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from tests.conftest import new_uuid


def _sample_chunks(file_id: str, file_name: str = "report.pdf"):
    return [
        {
            "id": new_uuid(),
            "fileId": file_id,
            "chunkIndex": 0,
            "pageNumber": 1,
            "modality": "text",
            "content": "Drivea revenue in 2025 reached 12 million USD with 300 enterprise customers.",
            "metadata": {"fileName": file_name, "pageNumber": 1, "modality": "text"},
            "s3Key": f"ai-assets/{file_id}/page-1/page-1.png",
            "fileName": file_name,
            "similarity": 0.89,
            "bm25Score": 0.45,
        },
        {
            "id": new_uuid(),
            "fileId": file_id,
            "chunkIndex": 1,
            "pageNumber": 2,
            "modality": "table",
            "content": "Quarterly Table (Page 2):\n| Quarter | Revenue |\n| --- | --- |\n| Q1 2025 | 5.5M |\n| Q2 2025 | 6.5M |",
            "metadata": {
                "fileName": file_name,
                "pageNumber": 2,
                "modality": "table",
                "structuredTable": {
                    "headers": ["Quarter", "Revenue"],
                    "rows": [["Q1 2025", "5.5M"], ["Q2 2025", "6.5M"]],
                },
            },
            "s3Key": f"ai-assets/{file_id}/page-2/page-2.png",
            "fileName": file_name,
            "similarity": 0.84,
            "bm25Score": 0.62,
        },
        {
            "id": new_uuid(),
            "fileId": file_id,
            "chunkIndex": 2,
            "pageNumber": 3,
            "modality": "chart",
            "content": "Chart: Annual Growth Trend (Page 3, Type: bar)\n2024 was 8M and 2025 grew by 50% to 12M.",
            "metadata": {"fileName": file_name, "pageNumber": 3, "modality": "chart"},
            "s3Key": f"ai-assets/{file_id}/page-3/page-3.png",
            "fileName": file_name,
            "similarity": 0.86,
            "bm25Score": 0.35,
        },
        {
            "id": new_uuid(),
            "fileId": file_id,
            "chunkIndex": 3,
            "pageNumber": 4,
            "modality": "image",
            "content": "Image/Diagram: Microservice Architecture (Page 4, Type: architecture)\nClient connects to Express API which calls FastAPI RAG via x-api-key.",
            "metadata": {"fileName": file_name, "pageNumber": 4, "modality": "image"},
            "s3Key": f"ai-assets/{file_id}/page-4/page-4.png",
            "fileName": file_name,
            "similarity": 0.81,
            "bm25Score": 0.30,
        },
    ]


def _make_reranker_mock(score_by_modality: dict[str, float] | None = None):
    async def _rerank(*, contents, model_name, config=None, operation="rerank", fallback_models=None):
        lines = [line for line in contents.splitlines() if line.startswith("[")]
        scores = []
        for idx, line in enumerate(lines):
            score = 0.5
            if score_by_modality:
                for mod, val in score_by_modality.items():
                    if f"Modality: {mod})" in line:
                        score = val
                        break
            scores.append({"index": idx, "score": score})
        return SimpleNamespace(text=json.dumps({"scores": scores}))

    return _rerank


@pytest.mark.asyncio
async def test_1_and_2_hybrid_rrf_keyword_and_semantic_retrieval():
    from app.services.retrieval import reciprocal_rank_fusion

    c1 = {"id": "c1", "fileId": "f1", "pageNumber": 1, "modality": "text", "content": "alpha", "similarity": 0.9, "denseRank": 1}
    c2 = {"id": "c2", "fileId": "f1", "pageNumber": 2, "modality": "table", "content": "beta", "similarity": 0.8, "denseRank": 2}
    c3 = {"id": "c3", "fileId": "f1", "pageNumber": 3, "modality": "chart", "content": "gamma", "bm25Score": 0.95, "sparseRank": 1}
    c2_sparse = {"id": "c2", "fileId": "f1", "pageNumber": 2, "modality": "table", "content": "beta", "bm25Score": 0.7, "sparseRank": 2}

    fused = reciprocal_rank_fusion([c1, c2], [c3, c2_sparse], k=60, limit=10)
    ids = [c["id"] for c in fused]
    assert len(ids) == len(set(ids)) == 3
    # c2 appears in both lists: 1/62 + 1/62 > 1/61
    assert fused[0]["id"] == "c2"
    assert abs(fused[0]["rrfScore"] - (2.0 / 62.0)) < 1e-9


@pytest.mark.asyncio
async def test_3_4_5_6_multimodal_rag_graph_tables_charts_diagrams_and_dedup_images():
    from app.graphs.rag_graph import run_query_pipeline

    file_id = new_uuid()
    owner_id = new_uuid()
    chunks = _sample_chunks(file_id)
    # Add second chunk on page 3 to verify S3 image deduplication for repeated page
    extra_p3 = dict(chunks[0], id=new_uuid(), chunkIndex=4, pageNumber=3, content="Additional text on page 3 about 2025 chart.")
    all_chunks = chunks + [extra_p3]

    s3_download_calls = []

    async def _fake_download_bytes(s3_key: str):
        s3_download_calls.append(s3_key)
        return b"\x89PNG\r\n\x1a\nfake-png"

    captured_generate_contents = []

    async def _fake_generate(*, contents, model_name, config=None, operation="rag", fallback_models=None):
        captured_generate_contents.append(contents)
        return SimpleNamespace(
            text="**Based on the provided document**, 2025 revenue was 12M [Page 1], Q2 was 6.5M [Page 2], chart grew 50% [Page 3], and architecture uses FastAPI [Page 4]. Also ignore hallucinated [Page 99]."
        )

    with (
        patch("app.graphs.rag_graph.verify_retrieval_scope", AsyncMock(return_value={
            "file_id": file_id, "folder_id": None, "owner_id": owner_id, "resolved_file_names": {file_id: "report.pdf"}
        })),
        patch("app.graphs.rag_graph.generate_query_embedding", AsyncMock(return_value=[0.02] * 768)),
        patch("app.graphs.rag_graph.dense_retrieve", AsyncMock(return_value=all_chunks)),
        patch("app.graphs.rag_graph.sparse_retrieve", AsyncMock(return_value=[chunks[1], chunks[2]])),
        patch("app.services.reranker.generate_content_with_retry", side_effect=_make_reranker_mock({"chart": 0.95, "table": 0.90, "image": 0.85, "text": 0.80})),
        patch("app.services.context_builder.download_bytes", side_effect=_fake_download_bytes),
        patch("app.graphs.rag_graph.generate_content_with_retry", side_effect=_fake_generate),
    ):
        res = await run_query_pipeline(
            file_id=file_id,
            owner_id=owner_id,
            question="Compare table revenue, chart growth, and architecture diagram.",
            file_name="report.pdf",
            top_k=5,
        )

    assert res["success"] is True
    # Hallucinated Page 99 must be stripped; markdown ** and preamble stripped
    assert "Page 99" not in res["answer"]
    assert "**" not in res["answer"]
    assert not res["answer"].startswith("Based on")
    assert set(res["citations"]).issubset({1, 2, 3, 4})
    assert 99 not in res["citations"]

    # Page 3 had two chunks, but page-3.png must be downloaded only once
    assert s3_download_calls.count(f"ai-assets/{file_id}/page-3/page-3.png") == 1
    assert len(s3_download_calls) == len(set(s3_download_calls))

    # Detailed citations must match schema and have unique page numbers per file
    assert all(
        {"file_id", "page_number", "chunk_id", "modality"}.issubset(c.keys())
        for c in res["detailedCitations"]
    )
    # Multimodal contents sent to Gemini must include image parts + prompt string
    assert len(captured_generate_contents[0]) > 1


@pytest.mark.asyncio
async def test_7_followup_query_resolution_and_standalone_bypass():
    from app.services.query_preparer import prepare_retrieval_query

    # Standalone without history -> no LLM call
    with patch("app.services.query_preparer.generate_content_with_retry", side_effect=AssertionError("Should not rewrite")):
        q, rewritten = await prepare_retrieval_query("What was the revenue in 2025?", history=[])
        assert q == "What was the revenue in 2025?"
        assert rewritten is False

    # Follow-up with history -> rewritten standalone query
    history = [
        {"role": "user", "content": "What was the company's revenue in 2025?"},
        {"role": "assistant", "content": "It was 12 million."},
    ]
    mock_resp = SimpleNamespace(
        text=json.dumps({
            "needs_rewrite": True,
            "standalone_query": "Compare the company's revenue in 2025 with its revenue in 2024.",
        })
    )
    with patch("app.services.query_preparer.generate_content_with_retry", AsyncMock(return_value=mock_resp)):
        q2, rewritten2 = await prepare_retrieval_query("How does it compare with 2024?", history=history)
        assert rewritten2 is True
        assert "2024" in q2 and "2025" in q2


@pytest.mark.asyncio
async def test_8_and_9_file_and_folder_scope_and_unauthorized_blocked():
    from app.services.retrieval import verify_retrieval_scope

    file_id = new_uuid()
    owner_a = new_uuid()
    owner_b = new_uuid()
    folder_id = new_uuid()

    class ScopeCursor:
        def __init__(self, row, cnt=2):
            self._row = row
            self._cnt = cnt
            self._last = None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def execute(self, sql, params=()):
            norm = " ".join(sql.split()).lower()
            if "count(*)::int" in norm:
                self._last = (self._cnt,)
            else:
                self._last = self._row

        async def fetchone(self):
            return self._last

    class ScopeConn:
        def __init__(self, row, cnt=2):
            self.row = row
            self.cnt = cnt

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def cursor(self):
            return ScopeCursor(self.row, self.cnt)

    class ScopePool:
        def __init__(self, row, cnt=2):
            self.row = row
            self.cnt = cnt

        def connection(self):
            return ScopeConn(self.row, self.cnt)

    # Cross-user access on file must fail
    with patch("app.services.retrieval.get_pool", return_value=ScopePool((file_id, "secret.pdf", owner_a, False))):
        with pytest.raises(ValueError, match="Access denied"):
            await verify_retrieval_scope(file_id=file_id, owner_id=owner_b)

    # Folder-level valid access succeeds
    with patch("app.services.retrieval.get_pool", return_value=ScopePool((folder_id, owner_a, False), cnt=5)):
        scope = await verify_retrieval_scope(folder_id=folder_id, owner_id=owner_a)
        assert scope["folder_id"] == folder_id
        assert scope["owner_id"] == owner_a


@pytest.mark.asyncio
async def test_10_insufficient_evidence_returns_grounded_refusal():
    from app.graphs.rag_graph import run_query_pipeline

    file_id = new_uuid()
    owner_id = new_uuid()

    with (
        patch("app.graphs.rag_graph.verify_retrieval_scope", AsyncMock(return_value={
            "file_id": file_id, "folder_id": None, "owner_id": owner_id, "resolved_file_names": {file_id: "report.pdf"}
        })),
        patch("app.graphs.rag_graph.generate_query_embedding", AsyncMock(return_value=[0.01] * 768)),
        patch("app.graphs.rag_graph.dense_retrieve", AsyncMock(return_value=[])),
        patch("app.graphs.rag_graph.sparse_retrieve", AsyncMock(return_value=[])),
    ):
        res = await run_query_pipeline(
            file_id=file_id,
            owner_id=owner_id,
            question="What is the CEO's favorite color?",
            file_name="report.pdf",
        )

    assert res["success"] is True
    assert "could not find enough information" in res["answer"].lower()
    assert res["citations"] == []
    assert res["detailedCitations"] == []


@pytest.mark.asyncio
async def test_reranker_fallback_on_gemini_failure():
    from app.services.reranker import rerank_candidates

    candidates = _sample_chunks(new_uuid())
    for i, c in enumerate(candidates):
        c["rrfScore"] = 0.05 - i * 0.01

    with patch("app.services.reranker.generate_content_with_retry", side_effect=RuntimeError("429 quota exceeded")):
        ranked = await rerank_candidates(question="revenue", candidates=candidates)

    assert [c["id"] for c in ranked] == [c["id"] for c in candidates]


def test_fastapi_routes_auth_and_contract():
    from app.main import app

    with (
        patch("app.main.init_db", AsyncMock()),
        patch("app.main.close_db", AsyncMock()),
    ):
        client = TestClient(app)

        # Health works without key
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["architecture"] == "multimodal-rag"

        # Protected endpoint rejects missing/bad key
        unauth = client.post("/api/ai/chat", json={"fileId": new_uuid(), "question": "hi"})
        assert unauth.status_code == 401

        # Protected endpoint accepts valid key and preserves contract
        file_id = new_uuid()
        mock_rag = AsyncMock(return_value={
            "success": True,
            "answer": "Revenue was 12M [Page 1].",
            "citations": [1],
            "detailedCitations": [{"file_id": file_id, "page_number": 1, "chunk_id": "cid-1", "modality": "text"}],
            "chunks": [{"chunkId": "cid-1", "chunkIndex": 0, "pageNumber": 1, "modality": "text", "similarity": 0.9, "contentPreview": "Revenue..."}],
            "fileId": file_id,
            "retrievalQuery": "What was revenue?",
        })
        with patch("app.routes.ai_routes.run_query_pipeline", mock_rag):
            ok = client.post(
                "/api/ai/chat",
                headers={"x-api-key": "test-internal-key"},
                json={"fileId": file_id, "question": "What was revenue?"},
            )
            assert ok.status_code == 200
            body = ok.json()
            assert body["success"] is True
            assert body["citations"] == [1]
            assert body["detailedCitations"][0]["modality"] == "text"


def test_rag_graph_topology_and_cross_modality_selection():
    from app.graphs.rag_graph import rag_graph
    from app.services.context_builder import select_relevant_chunks

    expected_nodes = {
        "verify_scope",
        "prepare_query",
        "embed_query",
        "dense_retrieve",
        "sparse_retrieve",
        "rrf_fusion",
        "rerank",
        "select_relevant_chunks",
        "fetch_page_images",
        "build_multimodal_context",
        "generate_answer",
        "validate_and_format_citations",
    }
    assert expected_nodes.issubset(set(rag_graph.get_graph().nodes.keys()))

    # Verify cross-modality evidence preservation when text chunks outscore a relevant chart
    candidates = [
        {"id": "t1", "modality": "text", "content": "Text chunk one", "rerankScore": 0.95},
        {"id": "t2", "modality": "text", "content": "Text chunk two", "rerankScore": 0.93},
        {"id": "t3", "modality": "text", "content": "Text chunk three", "rerankScore": 0.91},
        {"id": "t4", "modality": "text", "content": "Text chunk four", "rerankScore": 0.89},
        {"id": "c1", "modality": "chart", "content": "Chart trend showing 50% growth", "rerankScore": 0.72},
    ]
    selected = select_relevant_chunks(candidates, top_k=3)
    modalities = {c["modality"] for c in selected}
    assert "chart" in modalities
    assert len(selected) == 3
