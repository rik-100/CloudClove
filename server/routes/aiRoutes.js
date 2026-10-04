import express from "express";
import { protect } from "../middlewares/auth.js";
import { chatWithPdf, ingestPdf, getPdfStatus } from "../controllers/aiProxyController.js";

const aiRouter = express.Router();

// Require user authentication for all AI routes
aiRouter.use(protect);

// Chat with PDF endpoint
aiRouter.post("/chat", chatWithPdf);

// Ingest PDF endpoint
aiRouter.post("/ingest", ingestPdf);

// Check indexing status endpoint
aiRouter.get("/status/:fileId", getPdfStatus);

export default aiRouter;
