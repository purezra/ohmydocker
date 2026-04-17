import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader, APIKeyQuery

from core.config import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
api_key_query = APIKeyQuery(name="api_key", auto_error=False)


def validate_service_api_key(provided_key: str | None) -> None:
    settings = get_settings()
    expected_key = settings.SERVICE_API_KEY.strip()

    if not expected_key:
        return

    if provided_key and secrets.compare_digest(provided_key, expected_key):
        return

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid API key",
    )


async def require_service_api_key(
    header_key: str | None = Security(api_key_header),
    query_key: str | None = Security(api_key_query),
) -> None:
    validate_service_api_key(header_key or query_key)
