"""
Clerk authentication: verify the session JWT against Clerk's JWKS.
"""

from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from config import settings

_bearer = HTTPBearer(auto_error=False)
_jwks_client: Optional[PyJWKClient] = None


def _get_jwks_client() -> PyJWKClient:
    global _jwks_client
    if not settings.CLERK_ISSUER_URL:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Authentication not configured. Set CLERK_ISSUER_URL.")
    if _jwks_client is None:
        _jwks_client = PyJWKClient(f"{settings.CLERK_ISSUER_URL.rstrip('/')}/.well-known/jwks.json")
    return _jwks_client


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


def verify_token(token: str) -> dict:
    """Decode and verify a Clerk JWT. Raises 401 on any problem."""
    try:
        signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=settings.CLERK_ISSUER_URL.rstrip("/"),
            options={"verify_aud": False},  # Clerk session tokens carry no audience
        )
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Session expired. Please sign in again.")
    except Exception as err:
        raise _unauthorized(f"Invalid token: {err}")


def get_current_user_id(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> str:
    """FastAPI dependency: the signed-in user's Clerk ID, or 401."""
    if credentials is None:
        raise _unauthorized("Not authenticated")
    user_id = verify_token(credentials.credentials).get("sub")
    if not user_id:
        raise _unauthorized("Invalid token: missing user ID")
    return user_id
