# Drivea Multimodal AI & RAG Microservice

A Python (**FastAPI + LangGraph + PyMuPDF + Google GenAI + pgvector + S3**) microservice providing **Multimodal Retrieval-Augmented Generation (RAG)** for PDF documents stored in **Drivea**.

---

## Architecture

### 1. Multimodal Document Ingestion Graph (`app/graphs/ingestion_graph.py`)
1. `check_index`: Validates existing chunk count and `document_index_status`, handles duplicate ingestion and `forceReindex`.
2. `download_and_parse_pdf`: Streams PDF to temporary disk storage, validates PDF integrity/encryption, and extracts page layout metadata via PyMuPDF.
3. `render_pages_and_detect_content`: Renders PDF pages to PNGs on disk, uploads them to S3 with deterministic keys, and identifies page modalities without storing raw binary payloads in graph state.
4. Parallel Modality Extraction (LangGraph `Send` fan-out in bounded batches):
   - `extract_text` (`app/extractors/text_extractor.py`): Reading-order text extraction with section heading preservation, configurable chunking/overlap, and Gemini Vision OCR fallback for scanned pages.
   - `extract_tables` (`app/extractors/table_extractor.py`): PyMuPDF structural table extraction with multi-page continuation handling, structured JSON metadata, Markdown representation, and Gemini Vision fallback.
   - `analyze_charts` (`app/extractors/chart_analyzer.py`): Gemini Vision structured chart/graph understanding (axes, legend, trends, comparisons, uncertainty preservation).
   - `analyze_images` (`app/extractors/image_analyzer.py`): Gemini Vision diagram/flowchart/image understanding with decorative-element filtering.
5. `merge_extraction_results` & `normalize_and_validate_chunks`: Combines branch outputs into unified, independently searchable chunks (no parent-child hierarchy).
6. `generate_embeddings`: Batch textual embedding generation via `gemini-embedding-2` (768 dimensions) with retry/backoff.
7. `store_document_chunks`: Atomic PostgreSQL/pgvector transactional replacement and post-commit obsolete S3 asset cleanup.
8. `update_index_status`: Persists ingestion lifecycle status (`pending`, `processing`, `completed`, `failed`), modality counts, and extraction errors.

### 2. Multimodal RAG Query Graph (`app/graphs/rag_graph.py`)
1. `verify_scope`: Verifies file/folder/owner authorization against PostgreSQL `files`/`folders` and confirms indexed status.
2. `prepare_query`: Normalizes user question and resolves conversational follow-ups into a standalone retrieval query when needed.
3. `embed_query`: Generates and validates query embedding.
4. Parallel Hybrid Retrieval:
   - `dense_retrieve`: Scoped `pgvector` cosine similarity search.
   - `sparse_retrieve`: Scoped PostgreSQL Full-Text Search (`tsvector` + `ts_rank_cd`).
5. `rrf_fusion`: Reciprocal Rank Fusion (`1 / (k + rank)`), deduplicated by chunk ID.
6. `rerank`: Gemini reranking with configurable candidate limits and RRF fallback.
7. `select_relevant_chunks`: Relevance thresholding, deduplication, cross-modality evidence preservation, and character budget enforcement.
8. `fetch_page_images`: Deduplicated S3 page image fetching to temporary disk storage.
9. `build_multimodal_context`: Page-grouped multimodal prompt construction with structured tables, chart/image descriptions, and attached page images.
10. `generate_answer`: Evidence-grounded Gemini multimodal generation with configured model fallback.
11. `validate_and_format_citations`: Validates citations against retrieved evidence, deduplicates repeated page citations, and returns both `citations` and `detailedCitations`.

---

## Setup & Run

```powershell
cd AI
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

Configure `AI/.env` using `AI/.env.example`.
