import logging
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import verify_internal_key
from app.graphs.ingestion_graph import run_ingestion_pipeline
from app.graphs.rag_graph import run_query_pipeline
from app.schemas import (
    ChatRequest,
    ChatResponse,
    IngestRequest,
    IngestResponse,
    StatusResponse,
)
from app.services.index_status_service import get_document_indexing_status

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai", dependencies=[Depends(verify_internal_key)])


@router.post("/ingest", response_model=IngestResponse)
async def ingest_document(payload: IngestRequest):
    try:
        result = await run_ingestion_pipeline(
            file_id=payload.fileId,
            file_name=payload.fileName,
            file_url=payload.fileUrl,
            force_reindex=payload.forceReindex,
        )
        return result
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except Exception as err:
        logger.exception("[AIController:ingest_document] Error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(err) or "Failed to ingest document",
        ) from err


@router.post("/chat", response_model=ChatResponse)
async def chat_with_document(payload: ChatRequest):
    try:
        history = [msg.model_dump() for msg in payload.history]
        result = await run_query_pipeline(
            file_id=payload.fileId,
            folder_id=payload.folderId,
            owner_id=payload.ownerId,
            question=payload.question,
            history=history,
            file_name=payload.fileName,
            top_k=payload.topK,
        )
        return result
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except Exception as err:
        logger.exception("[AIController:chat_with_document] Error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(err) or "Failed to generate response",
        ) from err


@router.get("/status/{file_id}", response_model=StatusResponse)
async def get_status(file_id: str):
    try:
        doc_status = await get_document_indexing_status(file_id)
        return {
            "fileId": file_id,
            **doc_status,
        }
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except Exception as err:
        logger.exception("[AIController:get_status] Error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(err) or "Failed to check document status",
        ) from err
