from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import Header, HTTPException, status

from app.core.settings import settings


@dataclass(frozen=True)
class AuthContext:
    """Authenticated caller. user_id used for ACL; empty token mode → open lab."""

    user_id: str
    authenticated: bool


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def parse_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


async def get_auth_context(
    authorization: str | None = Header(default=None),
    x_stratum_user: str | None = Header(default=None, alias="X-Stratum-User"),
) -> AuthContext:
    """Resolve document identity from configured credentials on shared deployments."""
    shared_token = settings.api_token.strip()
    if not settings.auth_enabled:
        if settings.deploy_mode == "lab":
            return AuthContext(user_id=(x_stratum_user or "").strip() or "anonymous", authenticated=False)
        raise HTTPException(status_code=503, detail="Настройте аутентификацию STRATUM")

    provided = parse_bearer(authorization)
    if not provided:
        raise _unauthorized("Требуется Authorization: Bearer")
    provided_bytes = provided.encode()
    identities = [
        user_id
        for user_id, token in settings.user_tokens.items()
        if token.get_secret_value()
        and secrets.compare_digest(provided_bytes, token.get_secret_value().encode())
    ]
    if shared_token and secrets.compare_digest(provided_bytes, shared_token.encode()):
        identities.append("operator")
    if len(identities) != 1:
        raise _unauthorized("Недействительный токен STRATUM")
    return AuthContext(user_id=identities[0], authenticated=True)


def assert_reset_allowed(auth: AuthContext) -> None:
    if settings.disable_reset or settings.deploy_mode != "lab":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="POST /api/reset отключён (STRATUM_DISABLE_RESET=1)",
        )
    if settings.auth_enabled and not auth.authenticated:
        raise _unauthorized("reset требует Bearer-токен")
