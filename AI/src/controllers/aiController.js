import { runIngestionPipeline } from '../pipelines/ingestionPipeline.js';
import { runQueryPipeline } from '../pipelines/queryPipeline.js';
import { getDocumentIndexingStatus } from '../retrieval/retrievalService.js';

/**
 * Handle document ingestion request
 * POST /api/ai/ingest
 */
export async function ingestDocument(req, res) {
  try {
    const { fileId, fileName, fileUrl, forceReindex } = req.body;

    if (!fileId) {
      return res.status(400).json({ error: 'fileId is required' });
    }
    if (!fileUrl) {
      return res.status(400).json({ error: 'fileUrl is required for ingestion' });
    }

    const result = await runIngestionPipeline({
      fileId,
      fileName,
      fileUrl,
      forceReindex: Boolean(forceReindex),
    });

    return res.status(200).json(result);
  } catch (error) {
    console.error('[AIController:ingestDocument] Error:', error.message);
    return res.status(500).json({
      error: error.message || 'Failed to ingest document',
    });
  }
}

/**
 * Handle RAG query/chat request
 * POST /api/ai/chat
 */
export async function chatWithDocument(req, res) {
  try {
    const { fileId, question, history, fileName, topK } = req.body;

    if (!fileId) {
      return res.status(400).json({ error: 'fileId is required' });
    }
    if (!question || typeof question !== 'string') {
      return res.status(400).json({ error: 'question string is required' });
    }

    const result = await runQueryPipeline({
      fileId,
      question,
      history: Array.isArray(history) ? history : [],
      fileName,
      topK,
    });

    return res.status(200).json(result);
  } catch (error) {
    console.error('[AIController:chatWithDocument] Error:', error.message);
    const status = error.message.includes('not been indexed') ? 400 : 500;
    return res.status(status).json({
      error: error.message || 'Failed to generate response',
    });
  }
}

/**
 * Check if a document is indexed in pgvector
 * GET /api/ai/status/:fileId
 */
export async function getStatus(req, res) {
  try {
    const { fileId } = req.params;
    if (!fileId) {
      return res.status(400).json({ error: 'fileId parameter is required' });
    }

    const status = await getDocumentIndexingStatus(fileId);
    return res.status(200).json({
      fileId,
      ...status,
    });
  } catch (error) {
    console.error('[AIController:getStatus] Error:', error.message);
    return res.status(500).json({
      error: error.message || 'Failed to check document status',
    });
  }
}
