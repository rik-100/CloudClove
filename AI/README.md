# Drivea AI & RAG Microservice

An independent, modular AI microservice providing **Retrieval-Augmented Generation (RAG)** for PDF documents stored in **Drivea**.

Users can select any PDF in their Drive and click **"Chat with PDF"** to ask questions grounded strictly in the document's content.

---

## 1. What the AI Service Does

- **PDF Ingestion & Text Extraction**: Extracts clean text from uploaded PDFs using `pdf-parse`.
- **Intelligent Chunking**: Splits extracted text into semantically aware overlapping chunks (default 1000 characters with 200 character overlap).
- **Vector Embedding**: Generates vector representations of document chunks using Google Gemini (`gemini-embedding-2`).
- **pgvector Vector Database**: Persists document chunks and embeddings in PostgreSQL with the `pgvector` extension.
- **Scoped Vector Retrieval**: Searches top-$K$ relevant chunks filtered strictly by `file_id` using cosine distance (`<=>`).
- **Prompt Construction & Generation**: Combines retrieved chunks with chat history and user queries to generate factually grounded answers using Google Gemini LLM (`gemini-3.8-flash`).

---

## 2. Architecture

```text
CLIENT (Next.js)
   │
   │ HTTP / JSON
   ▼
SERVER (Express :4000)
   │
   │ HTTP / JSON (Internal Service Call)
   ▼
AI SERVICE (Express :5001)
   │
   ├── Ingestion Pipeline
   │     PDF URL ➔ pdfExtractor ➔ chunker ➔ embeddingService ➔ pgvector (document_chunks)
   │
   └── Query Pipeline
         Question ➔ embeddingService ➔ pgvector retrieval ➔ promptBuilder ➔ Gemini LLM ➔ Answer
```

---

## 3. Folder Structure

```text
AI/
├── src/
│   ├── config/
│   │   ├── aiConfig.js         # Centralized configuration reading environment variables
│   │   └── db.js               # PostgreSQL connection & pgvector table initialization
│   ├── ingestion/
│   │   ├── pdfExtractor.js     # Extracts clean text from PDF URLs or buffers
│   │   └── chunker.js          # Splits text into overlapping chunks
│   ├── embeddings/
│   │   └── embeddingService.js # Google Gemini embedding API integration
│   ├── retrieval/
│   │   └── retrievalService.js # Scoped similarity search in pgvector
│   ├── generation/
│   │   ├── promptBuilder.js    # Constructs RAG prompts with context & history
│   │   └── llmService.js       # Calls Google Gemini LLM
│   ├── pipelines/
│   │   ├── ingestionPipeline.js# Orchestrates PDF ➔ Chunks ➔ Embeddings ➔ pgvector
│   │   └── queryPipeline.js    # Orchestrates Query ➔ Similarity Search ➔ Gemini ➔ Answer
│   ├── controllers/
│   │   └── aiController.js     # Thin HTTP controllers
│   ├── routes/
│   │   └── aiRoutes.js         # Express route definitions & internal auth
│   ├── app.js                  # Express app, middleware, and health check
│   └── server.js               # Microservice startup entry point
├── .env                        # Private environment variables (ignored by Git)
├── .env.example                # Example environment template
├── .gitignore
├── package.json
└── README.md
```

---

## 4. Installation & Setup

1. Navigate to the `AI/` directory:
   ```bash
   cd AI
   ```
2. Install dependencies:
   ```bash
   npm install
   ```

---

## 5. Environment Variables (`AI/.env`)

Configure the following variables in `AI/.env`:

| Variable | Description | Default |
| :--- | :--- | :--- |
| `PORT` | Port for the AI microservice | `5001` |
| `DATABASE_URL` | PostgreSQL connection string (Neon DB) | Required |
| `GOOGLE_API_KEY` | Google Gemini API key | Required |
| `LLM_MODEL` | Gemini generative model | `gemini-3.8-flash` |
| `EMBEDDING_MODEL` | Gemini embedding model | `gemini-embedding-2` |
| `EMBEDDING_DIMENSION` | Dimension of the embedding model | `768` |
| `TOP_K` | Number of chunks to retrieve for context | `5` |
| `CHUNK_SIZE` | Chunk size in characters | `1000` |
| `CHUNK_OVERLAP` | Overlap between adjacent chunks | `200` |
| `AI_SERVICE_API_KEY` | Secret token for server-to-AI authorization | `drivea_internal_ai_secret_key` |
| `SERVER_URL` | Origin of the main Drivea server | `http://localhost:4000` |

---

## 6. How to Enable pgvector in Neon

In Neon PostgreSQL, `pgvector` can be enabled by executing:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

> **Note:** The AI service automatically runs this command upon starting inside `src/config/db.js`.

---

## 7. Database Schema

The service creates and manages the `document_chunks` table:

```sql
CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_id UUID NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    chunk_index INT NOT NULL,
    content TEXT NOT NULL,
    embedding vector(768),
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_doc_chunks_file ON document_chunks (file_id);
CREATE INDEX IF NOT EXISTS idx_doc_chunks_file_idx ON document_chunks (file_id, chunk_index);
```

- Each row is linked to the original Drivea file via `file_id`.
- If a file is permanently deleted from Drivea, its chunks are automatically removed via `ON DELETE CASCADE`.

---

## 8. Ingestion & RAG Flow

### Ingestion Flow (`POST /api/ai/ingest`):
1. Client requests "Chat with PDF" or triggers ingestion.
2. Server verifies file ownership and retrieves a temporary pre-signed URL from S3/MinIO.
3. Server calls AI service `POST /api/ai/ingest` with `{ fileId, fileName, fileUrl }`.
4. AI service checks if `fileId` has already been indexed (skips if already indexed unless `forceReindex: true`).
5. AI downloads the PDF via `fileUrl`, extracts text, chunks it, generates embeddings, and saves into `document_chunks`.

### Query Flow (`POST /api/ai/chat`):
1. User types question into the right-side chat panel.
2. Client sends question + recent chat history to Server `POST /api/ai/chat`.
3. Server validates user authorization and forwards the request to AI Service `POST /api/ai/chat`.
4. AI service generates query embedding via `gemini-embedding-2`.
5. AI runs vector similarity search strictly scoped to the document:
   ```sql
   SELECT content, 1 - (embedding <=> $queryVector::vector) AS similarity
   FROM document_chunks
   WHERE file_id = $fileId
   ORDER BY embedding <=> $queryVector::vector ASC
   LIMIT 5;
   ```
6. AI formats the RAG prompt with retrieved excerpts + conversation history and calls Gemini LLM.
7. AI returns the grounded answer to Server, which forwards it to Client.

---

## 9. API Endpoints

### `GET /health`
Verifies service health and configuration.
- **Response**: `{ "status": "ok", "service": "AI", "model": "gemini-3.8-flash", "timestamp": "..." }`

### `POST /api/ai/ingest`
Indexes a document into pgvector.
- **Headers**: `x-api-key: <AI_SERVICE_API_KEY>`
- **Body**:
  ```json
  {
    "fileId": "uuid-of-file",
    "fileName": "sample.pdf",
    "fileUrl": "https://...",
    "forceReindex": false
  }
  ```

### `POST /api/ai/chat`
Performs a RAG question-answer query.
- **Headers**: `x-api-key: <AI_SERVICE_API_KEY>`
- **Body**:
  ```json
  {
    "fileId": "uuid-of-file",
    "fileName": "sample.pdf",
    "question": "What is the document about?",
    "history": [
      { "role": "user", "content": "..." },
      { "role": "assistant", "content": "..." }
    ]
  }
  ```

### `GET /api/ai/status/:fileId`
Checks if a file is already indexed.
- **Response**: `{ "fileId": "...", "isIndexed": true, "chunkCount": 12 }`

---

## 10. How to Start the AI Service

```bash
cd AI
npm run dev
# or
npm start
```

The service will run on `http://localhost:5001`.

---

## 11. Known Limitations

- **Scanned / Image PDFs**: Text extraction relies on standard PDF text streams. Scanned PDFs containing only images without text layers require OCR, which is not supported in this version.
- **File Types**: Currently scoped to PDF documents.
