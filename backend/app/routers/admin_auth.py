from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.deps import get_db
from app.db.models.auth import AdminUser
from app.schemas.auth import AdminMeResponse, LoginRequest
from app.security.auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_current_admin,
    verify_password,
)

# Deliberately NOT gated by get_current_admin — login must be reachable
# while logged out, and logout/me are handled explicitly below.
router = APIRouter(prefix="/api/admin/auth", tags=["admin-auth"])


@router.post("/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> AdminMeResponse:
    user = db.query(AdminUser).filter_by(username=payload.username, is_active=True).one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        # Same error for "no such user" and "wrong password" — don't leak which.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    token = create_session_token(user.username)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
        max_age=8 * 3600,
        path="/",
    )
    return AdminMeResponse(username=user.username)


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: AdminUser = Depends(get_current_admin)) -> AdminMeResponse:
    return AdminMeResponse(username=user.username)
