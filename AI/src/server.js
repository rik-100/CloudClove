import app from './app.js';
import { config } from './config/aiConfig.js';
import { initDb } from './config/db.js';

const PORT = config.port || 5001;

async function startServer() {
  try {
    // 1. Initialize PostgreSQL + pgvector schema
    await initDb();
  } catch (dbErr) {
    console.warn('[AI Server] Warning: Database connection/initialization had issues:', dbErr.message);
    console.warn('[AI Server] Server will still start, but RAG operations require a valid DATABASE_URL in AI/.env.');
  }

  // 2. Start HTTP listener
  app.listen(PORT, () => {
    console.log(`===============================================`);
    console.log(`  Drivea AI & RAG Microservice Running        `);
    console.log(`  Port:      ${PORT}                          `);
    console.log(`  Health:    http://localhost:${PORT}/health  `);
    console.log(`  LLM:       ${config.llmModel}               `);
    console.log(`  Embedding: ${config.embeddingModel}         `);
    console.log(`===============================================`);
  });
}

startServer();
