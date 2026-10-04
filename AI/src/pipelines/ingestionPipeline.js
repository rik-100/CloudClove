import { extractTextFromPdf } from '../ingestion/pdfExtractor.js';
import { chunkText } from '../ingestion/chunker.js';
import { generateEmbeddings } from '../embeddings/embeddingService.js';
import { getDocumentIndexingStatus } from '../retrieval/retrievalService.js';
import { getDb } from '../config/db.js';

/**
 * Orchestrates the full ingestion pipeline:
 * PDF -> Extract Text -> Chunk -> Generate Embeddings -> Store in PostgreSQL/pgvector
 * 
 * @param {object} params
 * @param {string} params.fileId - UUID of the file
 * @param {string} [params.fileName] - Name of the file
 * @param {string} [params.fileUrl] - Presigned or downloadable URL to the PDF
 * @param {Buffer} [params.buffer] - Direct Buffer of the PDF (alternative to fileUrl)
 * @param {boolean} [params.forceReindex] - If true, replaces existing chunks
 * @returns {Promise<{ success: boolean, message: string, chunkCount: number, numPages?: number }>}
 */
export async function runIngestionPipeline({ fileId, fileName = '', fileUrl = null, buffer = null, forceReindex = false }) {
  if (!fileId) {
    throw new Error('fileId is required for document ingestion');
  }

  const sql = getDb();

  // 1. Check if document is already indexed
  const status = await getDocumentIndexingStatus(fileId);
  if (status.isIndexed && !forceReindex) {
    return {
      success: true,
      alreadyIndexed: true,
      message: `Document is already indexed (${status.chunkCount} chunks).`,
      chunkCount: status.chunkCount,
    };
  }

  const inputSource = buffer || fileUrl;
  if (!inputSource) {
    throw new Error('Either fileUrl or buffer must be provided for ingestion');
  }

  console.log(`[IngestionPipeline] Starting ingestion for file: ${fileName || fileId}`);

  // 2. Extract text from PDF
  const { text, numPages, info } = await extractTextFromPdf(inputSource);
  if (!text || text.trim().length === 0) {
    throw new Error('The PDF contains no extractable text (it may be scanned/image-only).');
  }

  // 3. Chunk text
  const chunks = chunkText(text);
  if (chunks.length === 0) {
    throw new Error('Failed to create text chunks from document content.');
  }
  console.log(`[IngestionPipeline] Created ${chunks.length} chunks across ${numPages} page(s).`);

  // 4. Generate embeddings for all chunks
  const chunkTexts = chunks.map((c) => c.text);
  const embeddings = await generateEmbeddings(chunkTexts);

  if (embeddings.length !== chunks.length) {
    throw new Error(`Embedding count mismatch: expected ${chunks.length}, got ${embeddings.length}`);
  }

  // 5. Delete existing chunks if forceReindex to maintain idempotency
  if (status.isIndexed) {
    await sql.query(`DELETE FROM document_chunks WHERE file_id = $1`, [fileId]);
    console.log(`[IngestionPipeline] Removed old chunks for file ${fileId}`);
  }

  // 6. Store chunks + vectors in PostgreSQL/pgvector
  for (let i = 0; i < chunks.length; i++) {
    const chunk = chunks[i];
    const embedding = embeddings[i];
    const vectorString = `[${embedding.join(',')}]`;
    const metadata = JSON.stringify({
      fileName,
      numPages,
      charCount: chunk.charCount,
      title: info?.Title || null,
    });

    await sql.query(`
      INSERT INTO document_chunks (file_id, chunk_index, content, embedding, metadata)
      VALUES ($1, $2, $3, $4::vector, $5::jsonb)
    `, [fileId, chunk.index, chunk.text, vectorString, metadata]);
  }

  console.log(`[IngestionPipeline] Successfully stored ${chunks.length} chunks in pgvector for file ${fileId}.`);

  return {
    success: true,
    alreadyIndexed: false,
    message: `Document ingestion completed successfully (${chunks.length} chunks indexed).`,
    fileId,
    fileName,
    chunkCount: chunks.length,
    numPages,
  };
}
