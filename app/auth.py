import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Config

bearer = HTTPBearer(auto_error=False)


def require_jwt(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),  # noqa: B008
) -> str:
    """Validates the Bearer token and returns its subject, the operator for auditing."""
    try:
        claims = jwt.decode(
            credentials.credentials if credentials else "",
            Config.JWT_SECRET,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Token JWT ausente, inválido ou expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return str(claims["sub"])
