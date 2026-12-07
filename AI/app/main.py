import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import close_db, init_db
from app.routes.ai_routes import router as ai_router
from app.schemas import HealthResponse

# psycopg async pool on Windows requires SelectorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    yield
    await close_db()


app = FastAPI(
    title="Drivea AI Service",
    description="Python + LangGraph AI & RAG Microservice for Drivea",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "x-api-key"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"error": str(exc)})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.exception("[AI App Error]")
    return JSONResponse(
        status_code=500,
        content={"error": str(exc) or "Internal AI service error"},
    )


@app.get("/health", response_model=HealthResponse)
async def health_check():
    settings = get_settings()
    return {
        "status": "ok",
        "service": "AI",
        "architecture": "multimodal-rag",
        "model": settings.llm_model,
        "embeddingModel": settings.embedding_model,
        "s3Enabled": settings.is_s3_configured(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


app.include_router(ai_router)
