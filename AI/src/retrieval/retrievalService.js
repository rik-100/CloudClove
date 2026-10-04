import { getDb } from '../config/db.js';
import { config } from '../config/aiConfig.js';

/**
 * Searches pgvector for the most similar chunks belonging strictly to the given fileId.
 * 
 * @param {string} fileId - UUID of the file in Drivea
 * @param {number[]} queryEmbedding - Vector array of query embedding
 * @param {number} [topK] - Max chunks to return
 * @returns {Promise<Array<{ id: string, chunk_index: number, content: string, similarity: number, metadata: any }>>}
 */
export async function retrieveRelevantChunks(fileId, queryEmbedding, topK = null) {
  if (!fileId) {
    throw new Error('fileId is required for retrieval');
  }
  if (!queryEmbedding || !Array.isArray(queryEmbedding)) {
    throw new Error('Valid queryEmbedding array is required for retrieval');
  }

  const sql = getDb();
  const limit = topK || config.topK || 5;

  // Format vector array for pgvector input: e.g. '[0.123, -0.456, ...]'
  const vectorString = `[${queryEmbedding.join(',')}]`;

  try {
    const rows = await sql.query(`
      SELECT 
        id,
        chunk_index,
        content,
        metadata,
        1 - (embedding <=> $1::vector) AS similarity
      FROM document_chunks
      WHERE file_id = $2
      ORDER BY embedding <=> $1::vector ASC
      LIMIT $3
    `, [vectorString, fileId, limit]);

    return rows.map((row) => ({
      id: row.id,
      chunkIndex: row.chunk_index,
      content: row.content,
      similarity: parseFloat(row.similarity) || 0,
      metadata: row.metadata || {},
    }));
  } catch (error) {
    console.error(`[RetrievalService] Error retrieving chunks for file ${fileId}:`, error.message);
    throw new Error(`Vector retrieval failed: ${error.message}`);
  }
}

/**
 * Checks if a given file has already been indexed in pgvector.
 * 
 * @param {string} fileId
 * @returns {Promise<{ isIndexed: boolean, chunkCount: number }>}
 */
export async function getDocumentIndexingStatus(fileId) {
  if (!fileId) {
    return { isIndexed: false, chunkCount: 0 };
  }

  const sql = getDb();
  try {
    const rows = await sql.query(`
      SELECT COUNT(*)::int AS count
      FROM document_chunks
      WHERE file_id = $1
    `, [fileId]);

    const chunkCount = rows[0]?.count || 0;
    return {
      isIndexed: chunkCount > 0,
      chunkCount,
    };
  } catch (error) {
    console.error(`[RetrievalService] Error checking index status for file ${fileId}:`, error.message);
    throw error;
  }
}
