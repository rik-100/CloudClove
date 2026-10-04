import dotenv from 'dotenv';
dotenv.config();

export const config = {
  port: parseInt(process.env.PORT, 10) || 5001,
  databaseUrl: process.env.DATABASE_URL || '',
  googleApiKey: (process.env.GOOGLE_API_KEY || process.env.GEMINI_API_KEY || '').trim(),
  llmModel: process.env.LLM_MODEL || 'gemini-3.8-flash',
  embeddingModel: process.env.EMBEDDING_MODEL || 'gemini-embedding-2',
  embeddingDimension: parseInt(process.env.EMBEDDING_DIMENSION, 10) || 768,
  topK: parseInt(process.env.TOP_K, 10) || 5,
  chunkSize: parseInt(process.env.CHUNK_SIZE, 10) || 1000,
  chunkOverlap: parseInt(process.env.CHUNK_OVERLAP, 10) || 200,
  aiServiceApiKey: process.env.AI_SERVICE_API_KEY || '',
  serverUrl: process.env.SERVER_URL || 'http://localhost:4000',
};

/**
 * Returns the Google Gemini API key, dynamically reloading .env if it was empty at startup.
 */
export function getApiKey() {
  let key = (config.googleApiKey || process.env.GOOGLE_API_KEY || process.env.GEMINI_API_KEY || '').trim();
  if (!key) {
    dotenv.config({ override: true });
    key = (process.env.GOOGLE_API_KEY || process.env.GEMINI_API_KEY || '').trim();
    if (key) {
      config.googleApiKey = key;
    }
  }
  return key;
}
