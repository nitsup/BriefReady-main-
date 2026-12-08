"""Supabase access-token verification for authenticated API dependencies."""

from dataclasses import dataclass, field
from functools import lru_cache
from json import JSONDecodeError
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import (
    PyJWKClientConnectionError,
    PyJWKClientError,
    PyJWKError,
    PyJWKSetError,
    PyJWTError,
)

from app.config import Settings, get_settings

_SIGNING_ALGORITHM = "ES256"
_JWKS_REFRESH_COOLDOWN_SECONDS = 30
_bearer_scheme = HTTPBearer(auto_error=False)


class _JWKSResponseError(Exception):
    """Raised when the configured JWKS endpoint returns an invalid response."""


class _SupabaseJWKClient(PyJWKClient):
    """PyJWKClient with explicit refresh policy and response error typing."""

    def __init__(self, jwks_url: str) -> None:
        super().__init__(
            jwks_url,
            cooldown_duration=_JWKS_REFRESH_COOLDOWN_SECONDS,
        )

    def fetch_data(self) -> Any:
        try:
            return super().fetch_data()
        except PyJWKClientConnectionError:
            raise
        except (
            JSONDecodeError,
            UnicodeDecodeError,
            PyJWKClientError,
            RuntimeError,
        ) as exc:
            raise _JWKSResponseError from exc


@dataclass(frozen=True)
class VerifiedUser:
    """Identity extracted from a successfully verified Supabase JWT."""

    user_id: UUID
    access_token: str = field(repr=False)


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    """Reuse a JWKS client so its short-lived key-set cache is shared safely."""
    return _SupabaseJWKClient(jwks_url)


def _verify_access_token(token: str, settings: Settings) -> VerifiedUser:
    """Verify a Supabase JWT and return only its authenticated user identifier."""
    issuer = settings.supabase_auth_issuer
    jwks_url = settings.supabase_jwks_url
    if issuer is None or jwks_url is None:
        raise RuntimeError("Supabase JWT verification is not configured.")

    header = jwt.get_unverified_header(token)
    if header.get("alg") != _SIGNING_ALGORITHM or not isinstance(header.get("kid"), str):
        raise jwt.InvalidTokenError("Unsupported signing algorithm or missing key ID.")

    signing_key = _get_jwks_client(jwks_url).get_signing_key_from_jwt(token)
    if signing_key.algorithm_name != _SIGNING_ALGORITHM:
        raise jwt.InvalidTokenError("The signing key does not use ES256.")

    claims = jwt.decode(
        token,
        signing_key.key,
        algorithms=[_SIGNING_ALGORITHM],
        audience=settings.supabase_jwt_audience,
        issuer=issuer,
        options={
            "require": ["aud", "exp", "iss", "sub"],
            "verify_aud": True,
            "verify_exp": True,
            "verify_iss": True,
            "verify_nbf": True,
            "verify_signature": True,
        },
    )
    return VerifiedUser(user_id=UUID(claims["sub"]), access_token=token)


async def get_verified_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(_bearer_scheme),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VerifiedUser:
    """FastAPI dependency that requires a valid Supabase bearer access token."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if settings.supabase_auth_issuer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase JWT verification is not configured.",
        )

    try:
        return await run_in_threadpool(
            _verify_access_token,
            credentials.credentials,
            settings,
        )
    except PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase signing keys are unavailable.",
        ) from exc
    except _JWKSResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase signing keys could not be validated.",
        ) from exc
    except (PyJWKError, PyJWKSetError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase signing keys could not be validated.",
        ) from exc
    except (PyJWKClientError, PyJWTError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The bearer token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
