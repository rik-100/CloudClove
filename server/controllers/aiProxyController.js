import { sql } from "../config/db.js";
import { getSignedFileUrl } from "../utils/s3Helper.js";

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || "http://localhost:5001";
const AI_SERVICE_API_KEY = process.env.AI_SERVICE_API_KEY || "";

function getAiHeaders() {
    const headers = { "Content-Type": "application/json" };
    if (AI_SERVICE_API_KEY) {
        headers["x-api-key"] = AI_SERVICE_API_KEY;
    }
    return headers;
}

/**
 * Validates user ownership and access to the requested file
 */
async function getAuthorizedPdfFile(fileId, userId) {
    if (!fileId) {
        throw { status: 400, message: "File ID is required." };
    }

    const [file] = await sql`
        SELECT * FROM files 
        WHERE id = ${fileId} AND owner_id = ${userId} AND is_trashed = false
    `;

    if (!file) {
        throw { status: 404, message: "File not found or access denied." };
    }

    const isPdf = file.mime_type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    if (!isPdf) {
        throw { status: 400, message: "Only PDF documents are supported for Chat with PDF." };
    }

    return file;
}

/**
 * Handle document ingestion request
 * POST /api/ai/ingest
 */
export const ingestPdf = async (req, res) => {
    try {
        const { fileId, forceReindex = false } = req.body;
        const file = await getAuthorizedPdfFile(fileId, req.user.id);

        // Generate temporary pre-signed URL from S3/MinIO for the AI service
        const downloadUrl = await getSignedFileUrl(file.s3_key);

        // Call AI microservice ingestion endpoint
        const response = await fetch(`${AI_SERVICE_URL}/api/ai/ingest`, {
            method: "POST",
            headers: getAiHeaders(),
            body: JSON.stringify({
                fileId: file.id,
                fileName: file.name,
                fileUrl: downloadUrl,
                forceReindex,
            }),
        });

        const data = await response.json();
        if (!response.ok) {
            return res.status(response.status).json({ error: data.error || "AI service ingestion failed." });
        }

        return res.status(200).json(data);
    } catch (error) {
        console.error("[aiProxyController:ingestPdf] Error:", error.message || error);
        return res.status(error.status || 500).json({ error: error.message || "Failed to process PDF for AI." });
    }
};

/**
 * Handle chat query with PDF
 * POST /api/ai/chat
 */
export const chatWithPdf = async (req, res) => {
    try {
        const { fileId, question, history } = req.body;
        if (!question?.trim()) {
            return res.status(400).json({ error: "Question cannot be empty." });
        }

        const file = await getAuthorizedPdfFile(fileId, req.user.id);

        // 1. Ensure file is indexed in the AI service first
        const statusRes = await fetch(`${AI_SERVICE_URL}/api/ai/status/${file.id}`, {
            method: "GET",
            headers: getAiHeaders(),
        });

        let statusData = {};
        if (statusRes.ok) {
            statusData = await statusRes.json();
        }

        // If not indexed yet, auto-ingest seamlessly
        if (!statusData.isIndexed) {
            console.log(`[aiProxyController] File ${file.id} not yet indexed. Triggering auto-ingestion...`);
            const downloadUrl = await getSignedFileUrl(file.s3_key);
            const ingestRes = await fetch(`${AI_SERVICE_URL}/api/ai/ingest`, {
                method: "POST",
                headers: getAiHeaders(),
                body: JSON.stringify({
                    fileId: file.id,
                    fileName: file.name,
                    fileUrl: downloadUrl,
                    forceReindex: false,
                }),
            });

            if (!ingestRes.ok) {
                const ingestErr = await ingestRes.json();
                return res.status(ingestRes.status).json({ error: ingestErr.error || "Auto-ingestion of PDF failed." });
            }
        }

        // 2. Forward chat query to AI microservice with authenticated owner scope
        const response = await fetch(`${AI_SERVICE_URL}/api/ai/chat`, {
            method: "POST",
            headers: getAiHeaders(),
            body: JSON.stringify({
                fileId: file.id,
                ownerId: req.user.id,
                fileName: file.name,
                question: question.trim(),
                history: Array.isArray(history) ? history : [],
            }),
        });

        const data = await response.json();
        if (!response.ok) {
            return res.status(response.status).json({ error: data.error || "AI service chat failed." });
        }

        return res.status(200).json(data);
    } catch (error) {
        console.error("[aiProxyController:chatWithPdf] Error:", error.message || error);
        return res.status(error.status || 500).json({ error: error.message || "Failed to communicate with AI service." });
    }
};

/**
 * Check PDF indexing status
 * GET /api/ai/status/:fileId
 */
export const getPdfStatus = async (req, res) => {
    try {
        const file = await getAuthorizedPdfFile(req.params.fileId, req.user.id);

        const response = await fetch(`${AI_SERVICE_URL}/api/ai/status/${file.id}`, {
            method: "GET",
            headers: getAiHeaders(),
        });

        const data = await response.json();
        if (!response.ok) {
            return res.status(response.status).json({ error: data.error || "Failed to get AI status." });
        }

        return res.status(200).json({ ...data, fileName: file.name });
    } catch (error) {
        console.error("[aiProxyController:getPdfStatus] Error:", error.message || error);
        return res.status(error.status || 500).json({ error: error.message || "Failed to get PDF status." });
    }
};
