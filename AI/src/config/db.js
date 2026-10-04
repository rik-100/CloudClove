import { neon } from '@neondatabase/serverless';
import { config } from './aiConfig.js';

let sqlClient = null;

export function getDb() {
  if (!config.databaseUrl) {
    throw new Error('DATABASE_URL is not set in AI/.env');
  }
  if (!sqlClient) {
    sqlClient = neon(config.databaseUrl);
  }
  return sqlClient;
}

export async function initDb() {
  if (!config.databaseUrl) {
    console.warn('[AI DB] Warning: DATABASE_URL is not configured yet. Database tables initialization skipped.');
    return;
  }

  const sql = getDb();
  try {
    // 1. Verify / Enable pgvector extension
    try {
      await sql.query('CREATE EXTENSION IF NOT EXISTS vector');
      console.log('[AI DB] pgvector extension verified.');
    } catch (extErr) {
      console.error('[AI DB] Could not enable pgvector extension. Please ensure pgvector is available in Neon:', extErr.message);
      throw extErr;
    }

    // 2. Create document_chunks table if it does not exist
    const dim = config.embeddingDimension;
    await sql.query(`
      CREATE TABLE IF NOT EXISTS document_chunks (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        file_id UUID NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        chunk_index INT NOT NULL,
        content TEXT NOT NULL,
        embedding vector(${dim}),
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
      );
    `);

    // 3. Create indexes for fast lookup by file_id
    await sql.query(`
      CREATE INDEX IF NOT EXISTS idx_doc_chunks_file ON document_chunks (file_id);
    `);
    await sql.query(`
      CREATE INDEX IF NOT EXISTS idx_doc_chunks_file_idx ON document_chunks (file_id, chunk_index);
    `);

    console.log('[AI DB] Database and document_chunks table initialized successfully.');
  } catch (error) {
    console.error('[AI DB] Database initialization failed:', error.message);
    throw error;
  }
}
