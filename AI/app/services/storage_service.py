import asyncio
import logging
import os
import shutil
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache
def _get_s3_client():
    settings = get_settings()
    if not settings.is_s3_configured():
        return None

    kwargs: dict = {
        "region_name": settings.aws_region or "us-east-1",
        "aws_access_key_id": settings.aws_access_key_id,
        "aws_secret_access_key": settings.aws_secret_access_key,
        "config": BotoConfig(
            s3={"addressing_style": "path"},
            connect_timeout=10,
            read_timeout=30,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    }
    if settings.aws_endpoint_url_s3:
        kwargs["endpoint_url"] = settings.aws_endpoint_url_s3

    return boto3.client("s3", **kwargs)


def create_run_temp_dir(prefix: str = "drivea_ai_") -> str:
    """Create an isolated temporary directory for a single graph execution."""
    settings = get_settings()
    base_dir = settings.temp_dir.strip() if settings.temp_dir else None
    if base_dir:
        os.makedirs(base_dir, exist_ok=True)
        path = Path(base_dir) / f"{prefix}{uuid.uuid4().hex[:12]}"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)
    return tempfile.mkdtemp(prefix=prefix)


def cleanup_temp_dir(temp_dir: str | None) -> None:
    """Safely remove a temporary run directory and all intermediate files."""
    if not temp_dir:
        return
    try:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)
    except Exception as err:
        logger.warning(f"[StorageService] Failed to clean temp dir {temp_dir}: {err}")


def build_page_image_s3_key(file_id: str, page_number: int) -> str:
    """Deterministic S3 key for a rendered PDF page image."""
    settings = get_settings()
    prefix = (settings.s3_ai_prefix or "ai-assets").strip("/")
    return f"{prefix}/{file_id}/page-{page_number}/page-{page_number}.png"


def build_asset_s3_key(file_id: str, page_number: int, asset_name: str) -> str:
    """Deterministic S3 key for a page-scoped visual asset."""
    settings = get_settings()
    prefix = (settings.s3_ai_prefix or "ai-assets").strip("/")
    return f"{prefix}/{file_id}/page-{page_number}/{asset_name}"


async def upload_bytes(
    s3_key: str,
    data: bytes,
    content_type: str = "image/png",
) -> str | None:
    """Upload binary bytes to S3/MinIO with bounded retries and exponential backoff."""
    client = _get_s3_client()
    if client is None:
        return None

    settings = get_settings()
    max_retries = max(1, settings.s3_max_retries)

    def _put():
        client.put_object(
            Bucket=settings.aws_s3_bucket,
            Key=s3_key,
            Body=data,
            ContentType=content_type,
        )

    for attempt in range(max_retries):
        try:
            await asyncio.to_thread(_put)
            return s3_key
        except (BotoCoreError, ClientError, OSError) as err:
            if attempt == max_retries - 1:
                logger.warning(f"[StorageService] Failed to upload {s3_key} after {max_retries} attempts: {err}")
                return None
            await asyncio.sleep(0.5 * (2**attempt))
        except Exception as err:
            logger.warning(f"[StorageService] Unexpected S3 upload error for {s3_key}: {err}")
            return None
    return None


async def upload_file_path(
    s3_key: str,
    file_path: str,
    content_type: str = "image/png",
) -> str | None:
    """Upload a local file to S3/MinIO without retaining bytes in graph state."""
    if not file_path or not os.path.exists(file_path):
        return None
    with open(file_path, "rb") as f:
        data = f.read()
    return await upload_bytes(s3_key=s3_key, data=data, content_type=content_type)


async def download_bytes(s3_key: str) -> bytes | None:
    """Download binary asset bytes from S3/MinIO with bounded retries."""
    if not s3_key:
        return None
    client = _get_s3_client()
    if client is None:
        return None

    settings = get_settings()
    max_retries = max(1, settings.s3_max_retries)

    def _get() -> bytes:
        resp = client.get_object(Bucket=settings.aws_s3_bucket, Key=s3_key)
        return resp["Body"].read()

    for attempt in range(max_retries):
        try:
            return await asyncio.to_thread(_get)
        except ClientError as err:
            code = err.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404", "NotFound"):
                logger.warning(f"[StorageService] S3 object not found: {s3_key}")
                return None
            if attempt == max_retries - 1:
                logger.warning(f"[StorageService] Failed to download {s3_key}: {err}")
                return None
            await asyncio.sleep(0.5 * (2**attempt))
        except Exception as err:
            if attempt == max_retries - 1:
                logger.warning(f"[StorageService] Failed to download {s3_key}: {err}")
                return None
            await asyncio.sleep(0.5 * (2**attempt))
    return None


async def cleanup_obsolete_file_assets(file_id: str, keep_keys: set[str] | list[str]) -> int:
    """Delete any S3 assets for file_id that are no longer referenced after reindexing."""
    client = _get_s3_client()
    if client is None:
        return 0

    settings = get_settings()
    prefix = f"{(settings.s3_ai_prefix or 'ai-assets').strip('/')}/{file_id}/"
    keep_set = {k for k in keep_keys if k}

    def _cleanup() -> int:
        deleted = 0
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=settings.aws_s3_bucket, Prefix=prefix):
            obsolete = [
                {"Key": obj["Key"]}
                for obj in page.get("Contents", [])
                if obj["Key"] not in keep_set
            ]
            if obsolete:
                client.delete_objects(
                    Bucket=settings.aws_s3_bucket,
                    Delete={"Objects": obsolete},
                )
                deleted += len(obsolete)
        return deleted

    try:
        return await asyncio.to_thread(_cleanup)
    except Exception as err:
        logger.warning(f"[StorageService] Failed to cleanup obsolete assets for {file_id}: {err}")
        return 0


async def delete_file_assets(file_id: str) -> None:
    """Delete all stored AI visual assets for a file_id."""
    await cleanup_obsolete_file_assets(file_id=file_id, keep_keys=set())
