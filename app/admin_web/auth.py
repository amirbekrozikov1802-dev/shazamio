"""Signed cookie session auth and CSRF protection for the Web Admin Panel."""

import hmac
import secrets

from fastapi import HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "tingla_admin_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days


def _serializer(settings: Settings) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.admin_secret_key, salt="tingla-admin-v1")


def verify_admin_id(admin_id_raw: str, settings: Settings) -> int | None:
    """Verify submitted Admin ID against configured ADMIN_IDS (fail-closed if empty)."""
    clean = admin_id_raw.strip()
    if not clean.isdigit() or not settings.admin_ids:
        return None
    for allowed_id in settings.admin_ids:
        if hmac.compare_digest(clean, str(allowed_id)):
            return allowed_id
    return None


def create_session_token(username: str, settings: Settings) -> str:
    payload = {"u": username, "csrf": secrets.token_urlsafe(24)}
    return _serializer(settings).dumps(payload)


def read_session(request: Request, settings: Settings) -> dict[str, str] | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    try:
        data = _serializer(settings).loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or not data.get("u") or not data.get("csrf"):
        return None
    return data


def require_admin_session(request: Request, settings: Settings) -> dict[str, str]:
    session = read_session(request, settings)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": f"{settings.admin_root_path}/login"},
        )
    return session


def verify_csrf(session: dict[str, str], csrf_token: str) -> None:
    if not csrf_token or not hmac.compare_digest(session["csrf"], csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")
