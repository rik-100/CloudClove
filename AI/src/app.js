import express from 'express';
import cors from 'cors';
import aiRouter from './routes/aiRoutes.js';
import { config } from './config/aiConfig.js';

const app = express();

// CORS configuration (allow requests from Drivea Server and local dev origins)
app.use(cors({
  origin: '*',
  methods: ['GET', 'POST', 'OPTIONS'],
  allowedHeaders: ['Content-Type', 'Authorization', 'x-api-key'],
}));

// Middlewares
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ extended: true, limit: '50mb' }));

// Health Check Endpoint (Section 33)
app.get('/health', (_req, res) => {
  res.status(200).json({
    status: 'ok',
    service: 'AI',
    model: config.llmModel,
    embeddingModel: config.embeddingModel,
    timestamp: new Date().toISOString(),
  });
});

// AI API Routes
app.use('/api/ai', aiRouter);

// 404 handler
app.use((_req, res) => {
  res.status(404).json({ error: 'Endpoint not found' });
});

// Central error handling middleware
app.use((err, _req, res, _next) => {
  console.error('[AI App Error]:', err);
  res.status(err.status || 500).json({
    error: err.message || 'Internal AI service error',
  });
});

export default app;
