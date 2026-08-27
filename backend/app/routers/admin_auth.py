from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.deps import get_db
from app.db.models.auth import AdminUser
from app.schemas.auth import AdminMeResponse, ChangePasswordRequest, LoginRequest
from app.security.auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_current_admin,
    hash_password,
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


@router.put("/password")
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(get_current_admin),
) -> dict:
    # Requires the CURRENT password even though the caller already has a
    # valid session — a stolen/left-open session cookie shouldn't be enough
    # on its own to lock the real admin out by changing their password.
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True}
