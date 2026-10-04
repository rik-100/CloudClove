import { generateEmbedding } from '../embeddings/embeddingService.js';
import { retrieveRelevantChunks, getDocumentIndexingStatus } from '../retrieval/retrievalService.js';
import { buildRagPrompt } from '../generation/promptBuilder.js';
import { generateAnswer } from '../generation/llmService.js';

/**
 * Orchestrates the full RAG query pipeline:
 * User Question -> Query Embedding -> Vector Search in pgvector -> Build Prompt -> LLM Answer
 * 
 * @param {object} params
 * @param {string} params.fileId - ID of the selected file
 * @param {string} params.question - User's question
 * @param {Array<{ role: 'user' | 'assistant', content: string }>} [params.history] - Prior messages in current chat
 * @param {string} [params.fileName] - Name of the file for prompt context
 * @param {number} [params.topK] - Max chunks to retrieve
 * @returns {Promise<{ success: boolean, answer: string, chunks: Array<any>, fileId: string }>}
 */
export async function runQueryPipeline({ fileId, question, history = [], fileName = '', topK = null }) {
  if (!fileId) {
    throw new Error('fileId is required to query a document');
  }
  if (!question || typeof question !== 'string' || !question.trim()) {
    throw new Error('A valid question string is required');
  }

  // 1. Verify that document has been indexed
  const status = await getDocumentIndexingStatus(fileId);
  if (!status.isIndexed) {
    throw new Error('This document has not been indexed yet. Ingestion is required before chatting.');
  }

  console.log(`[QueryPipeline] Processing query for file ${fileId}: "${question.slice(0, 60)}..."`);

  // 2. Generate embedding for user query
  const queryEmbedding = await generateEmbedding(question.trim());

  // 3. Retrieve Top-K relevant chunks scoped to this fileId
  const relevantChunks = await retrieveRelevantChunks(fileId, queryEmbedding, topK);

  // 4. Construct prompt with context excerpts and chat history
  const prompt = buildRagPrompt({
    question: question.trim(),
    chunks: relevantChunks,
    history,
    fileName,
  });

  // 5. Generate answer from Gemini LLM
  const answer = await generateAnswer(prompt);

  return {
    success: true,
    answer,
    chunks: relevantChunks.map((c) => ({
      chunkIndex: c.chunkIndex,
      similarity: Number(c.similarity.toFixed(4)),
      contentPreview: c.content.slice(0, 150) + (c.content.length > 150 ? '...' : ''),
    })),
    fileId,
  };
}
