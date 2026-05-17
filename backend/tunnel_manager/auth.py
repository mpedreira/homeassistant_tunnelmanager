"""
Bearer-token authentication for Tunnel Manager API.

The API key is read from the TUNNEL_MANAGER_API_KEY environment variable.
Comparison uses secrets.compare_digest to prevent timing attacks.

Header expected:
    Authorization: Bearer <token>
"""

import os
import secrets
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer_scheme = HTTPBearer(auto_error=False)

_cached_key: Optional[str] = None


def _get_api_key() -> str:
    global _cached_key
    if _cached_key is None:
        key = os.environ.get("TUNNEL_MANAGER_API_KEY", "").strip()
        if not key:
            raise RuntimeError(
                "TUNNEL_MANAGER_API_KEY environment variable is not set or empty"
            )
        _cached_key = key
    return _cached_key


async def require_auth(
    credentials: Annotated[
        Optional[HTTPAuthorizationCredentials], Depends(_bearer_scheme)
    ] = None,
) -> None:
    """FastAPI dependency. Raises 401 if the Bearer token is missing or wrong."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    api_key = _get_api_key()
    if not secrets.compare_digest(
        credentials.credentials.encode("utf-8"),
        api_key.encode("utf-8"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
