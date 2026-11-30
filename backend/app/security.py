import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, UserSession
from app.settings import settings

SESSION_COOKIE = "steritrack_session"
CSRF_COOKIE = "steritrack_csrf"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    iterations = 310_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt, expected = encoded.split("$", maxsplit=3)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def issue_session(db: Session, user: User) -> tuple[str, str, datetime]:
    session_token = secrets.token_urlsafe(36)
    csrf_token = secrets.token_urlsafe(24)
    expires_at = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    db.add(
        UserSession(
            token_hash=_digest(session_token),
            csrf_hash=_digest(csrf_token),
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    return session_token, csrf_token, expires_at


def cookie_options(expires_at: datetime) -> dict:
    return {
        "httponly": True,
        "secure": settings.session_cookie_secure,
        "samesite": "lax",
        "path": "/",
        "expires": expires_at,
    }


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required")
    session_row = db.scalar(select(UserSession).where(UserSession.token_hash == _digest(token)))
    if not session_row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    # PostgreSQL returns aware timestamps; normalize other supported test dialects.
    expires_at = session_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(status_code=403, detail="CSRF token missing or invalid")
        if not hmac.compare_digest(_digest(csrf_cookie), session_row.csrf_hash):
            raise HTTPException(status_code=403, detail="CSRF token is not valid for this session")

    user = db.get(User, session_row.user_id)
    if not user or not user.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")
    request.state.session = session_row
    return user


def allow_roles(*role_names: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in role_names:
            raise HTTPException(status_code=403, detail="Your role cannot perform this action")
        return user

    return dependency

