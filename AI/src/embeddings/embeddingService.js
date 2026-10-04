import { GoogleGenerativeAI } from '@google/generative-ai';
import { config, getApiKey } from '../config/aiConfig.js';

let genAIInstance = null;
let cachedKey = null;

function getGenAI() {
  const apiKey = getApiKey();
  if (!apiKey) {
    throw new Error('GOOGLE_API_KEY is not set in AI/.env. Please configure your Google Gemini API key.');
  }
  if (!genAIInstance || cachedKey !== apiKey) {
    genAIInstance = new GoogleGenerativeAI(apiKey);
    cachedKey = apiKey;
  }
  return genAIInstance;
}

/**
 * Generates an embedding vector for a single text string (e.g., user query).
 * 
 * @param {string} text 
 * @returns {Promise<number[]>} Array of floating point numbers (vector)
 */
export async function generateEmbedding(text) {
  if (!text || typeof text !== 'string') {
    throw new Error('Text is required to generate embedding');
  }

  const ai = getGenAI();
  const modelName = config.embeddingModel || 'gemini-embedding-2';
  const model = ai.getGenerativeModel({ model: modelName });

  try {
    const result = await model.embedContent({
      content: { role: 'user', parts: [{ text }] },
      outputDimensionality: config.embeddingDimension,
    });
    let values = result?.embedding?.values;
    if (!values) {
      throw new Error('Invalid response structure received from Gemini embedding API');
    }
    if (config.embeddingDimension && values.length > config.embeddingDimension) {
      values = values.slice(0, config.embeddingDimension);
    }
    return values;
  } catch (error) {
    console.error(`[EmbeddingService] Error embedding text:`, error.message);
    throw new Error(`Embedding generation failed: ${error.message}`);
  }
}

/**
 * Generates embeddings for an array of document chunks in batches.
 * 
 * @param {string[]} texts - Array of chunk texts
 * @param {number} batchSize - Number of chunks per batch
 * @returns {Promise<number[][]>} Array of embedding vectors
 */
export async function generateEmbeddings(texts, batchSize = 10) {
  if (!Array.isArray(texts) || texts.length === 0) {
    return [];
  }

  const ai = getGenAI();
  const modelName = config.embeddingModel || 'gemini-embedding-2';
  const model = ai.getGenerativeModel({ model: modelName });

  const allEmbeddings = [];

  const ensureDimension = (vals) => {
    if (Array.isArray(vals) && config.embeddingDimension && vals.length > config.embeddingDimension) {
      return vals.slice(0, config.embeddingDimension);
    }
    return vals;
  };

  // Process in small batches to respect rate limits
  for (let i = 0; i < texts.length; i += batchSize) {
    const batch = texts.slice(i, i + batchSize);

    try {
      // Use batchEmbedContents if supported by the model
      const batchResult = await model.batchEmbedContents({
        requests: batch.map((chunkText) => ({
          content: { role: 'user', parts: [{ text: chunkText }] },
          outputDimensionality: config.embeddingDimension,
        })),
      });

      if (batchResult?.embeddings && batchResult.embeddings.length === batch.length) {
        for (const emb of batchResult.embeddings) {
          allEmbeddings.push(ensureDimension(emb.values));
        }
      } else {
        // Fallback: Embed individually if batch response did not match
        for (const chunkText of batch) {
          const single = await model.embedContent({
            content: { role: 'user', parts: [{ text: chunkText }] },
            outputDimensionality: config.embeddingDimension,
          });
          allEmbeddings.push(ensureDimension(single?.embedding?.values));
        }
      }
    } catch (batchErr) {
      // Fallback: Embed individually if batchEmbedContents failed
      for (const chunkText of batch) {
        const single = await model.embedContent({
          content: { role: 'user', parts: [{ text: chunkText }] },
          outputDimensionality: config.embeddingDimension,
        });
        allEmbeddings.push(ensureDimension(single?.embedding?.values));
      }
    }
  }

  return allEmbeddings;
}
