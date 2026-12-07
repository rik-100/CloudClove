from fastapi import Header, HTTPException, status
from app.config import get_settings


async def verify_internal_key(
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
    authorization: str | None = Header(default=None, alias="authorization"),
) -> None:
    """Validate internal service-to-service API key when configured."""
    settings = get_settings()
    expected = settings.ai_service_api_key.strip()
    if not expected:
        return

    provided = x_api_key
    if not provided and authorization:
        if authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()

    if not provided or provided != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Invalid internal AI service API key",
        )
