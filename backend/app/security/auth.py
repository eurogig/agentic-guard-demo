"""Admin authentication: argon2id password hashing + JWT session cookie.

Enforcement pattern: `get_current_admin` is applied at the ROUTER level
(`APIRouter(dependencies=[Depends(get_current_admin)])`) for every
admin_* router in app/routers, so a newly added endpoint under one of
those routers is auth-gated structurally — nobody has to remember to
decorate it individually. This is the concrete fix for the old app's
"zero authentication anywhere" flaw and is covered by
tests/integration/test_auth_gating.py, which iterates every registered
route under /api/admin and asserts 401 without a cookie.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.deps import get_db
from app.db.models.auth import AdminUser

_hasher = PasswordHasher()

SESSION_COOKIE_NAME = "agd_session"
_JWT_ALGORITHM = "HS256"
_SESSION_TTL = timedelta(hours=8)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_session_token(username: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": username, "iat": now, "exp": now + _SESSION_TTL}
    return jwt.encode(payload, settings.jwt_secret, algorithm=_JWT_ALGORITHM)


def _decode_session_token(token: str) -> str:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[_JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from exc
    return payload["sub"]


def get_current_admin(
    agd_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> AdminUser:
    if not agd_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    username = _decode_session_token(agd_session)
    user = db.query(AdminUser).filter_by(username=username, is_active=True).one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user
