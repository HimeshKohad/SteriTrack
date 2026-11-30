from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, UserSession
from app.schemas import LoginRequest
from app.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    _digest,
    cookie_options,
    current_user,
    issue_session,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if not user or not user.active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Username or password is incorrect")

    token, csrf, expires_at = issue_session(db, user)
    options = cookie_options(expires_at)
    response.set_cookie(SESSION_COOKIE, token, **options)
    response.set_cookie(CSRF_COOKIE, csrf, **(options | {"httponly": False}))
    return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db), user: User = Depends(current_user)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        session_row = db.scalar(select(UserSession).where(UserSession.token_hash == _digest(token)))
        if session_row:
            db.delete(session_row)
            db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return None

