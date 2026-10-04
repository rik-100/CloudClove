import express from 'express';
import { ingestDocument, chatWithDocument, getStatus } from '../controllers/aiController.js';
import { config } from '../config/aiConfig.js';

const aiRouter = express.Router();

/**
 * Optional internal API key verification middleware.
 * If AI_SERVICE_API_KEY is configured in .env, validates 'x-api-key' header.
 */
function verifyInternalKey(req, res, next) {
  if (config.aiServiceApiKey) {
    const providedKey = req.headers['x-api-key'] || req.headers['authorization']?.replace(/^Bearer\s+/i, '');
    if (!providedKey || providedKey !== config.aiServiceApiKey) {
      return res.status(401).json({ error: 'Unauthorized: Invalid internal AI service API key' });
    }
  }
  next();
}

aiRouter.use(verifyInternalKey);

// Ingestion endpoint: extracts PDF text, chunks, embeds, and stores in pgvector
aiRouter.post('/ingest', ingestDocument);

// Chat endpoint: performs vector search in pgvector and answers using Gemini LLM
aiRouter.post('/chat', chatWithDocument);

// Status endpoint: checks whether file has already been indexed
aiRouter.get('/status/:fileId', getStatus);

export default aiRouter;
