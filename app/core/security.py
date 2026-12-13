"""Authentication, RBAC (Role-Based Access Control), and Rate Limiting.

Design choices (easy to explain in viva):
- Password hashing uses Python stdlib `hashlib.pbkdf2_hmac` with a per-user salt.
- Token signing uses `PyJWT` when installed, or a clean stdlib HMAC-SHA256 JWT
  fallback so local offline demos never break on missing optional wheels.
- Roles: `employee` < `it_agent` < `admin`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, Request

from app.core.config import get_settings

try:
    import jwt as _pyjwt  # type: ignore
except ImportError:  # pragma: no cover - fallback when PyJWT isn't installed
    _pyjwt = None

ROLE_ACCESS_LEVELS = {
    "employee": {"public", "employee"},
    "it_agent": {"public", "employee", "it_agent"},
    "admin": {"public", "employee", "it_agent", "admin"},
}


# ---------------------------------------------------------------------------
# Password Hashing (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------
def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    candidate = hash_password(password, salt=salt).split("$", 1)[1]
    return hmac.compare_digest(candidate, expected)


# ---------------------------------------------------------------------------
# JWT Creation & Verification
# ---------------------------------------------------------------------------
def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(payload: dict) -> str:
    settings = get_settings()
    exp = int(time.time()) + settings.jwt_expire_hours * 3600
    full_payload = {**payload, "exp": exp, "iat": int(time.time())}

    if _pyjwt is not None:
        return _pyjwt.encode(full_payload, settings.jwt_secret, algorithm="HS256")

    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64url_encode(json.dumps(full_payload).encode())
    sig = hmac.new(settings.jwt_secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    if _pyjwt is not None:
        try:
            return _pyjwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid or expired token") from exc

    try:
        header, body, sig = token.split(".")
        expected = _b64url_encode(
            hmac.new(settings.jwt_secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected):
            raise HTTPException(status_code=401, detail="Invalid token signature")
        payload = json.loads(_b64url_decode(body).decode())
        if int(payload.get("exp", 0)) < int(time.time()):
            raise HTTPException(status_code=401, detail="Token expired")
        return payload
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Malformed token") from exc


# ---------------------------------------------------------------------------
# FastAPI Auth Dependencies
# ---------------------------------------------------------------------------
def get_current_user(
    authorization: str = Header(default=""),
    x_admin_key: str = Header(default=""),
) -> dict:
    """Resolve authenticated user from Bearer JWT or legacy X-Admin-Key."""
    settings = get_settings()

    if authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        return decode_access_token(token)

    # Backwards-compatibility with base template's X-Admin-Key header
    if x_admin_key and hmac.compare_digest(x_admin_key, settings.admin_api_key):
        return {
            "username": "api-admin",
            "full_name": "API Key Admin",
            "role": "admin",
            "department": "IT Security",
        }

    raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")


def get_optional_user(
    authorization: str = Header(default=""),
    x_admin_key: str = Header(default=""),
) -> dict:
    """Return authenticated user if token provided, else a safe demo guest employee."""
    if authorization.startswith("Bearer ") or x_admin_key:
        return get_current_user(authorization=authorization, x_admin_key=x_admin_key)
    return {
        "username": "guest",
        "full_name": "Guest Employee",
        "role": "employee",
        "department": "General",
    }


def require_role(*allowed_roles: str) -> Callable:
    """Factory returning a FastAPI dependency that enforces RBAC."""

    def _checker(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied. Required role: {', '.join(allowed_roles)}.",
            )
        return user

    return _checker


def allowed_access_levels_for_role(role: str) -> set[str]:
    """Return which KB document ACL tags a given role may retrieve."""
    return ROLE_ACCESS_LEVELS.get(role, {"public", "employee"})


# ---------------------------------------------------------------------------
# Simple Sliding-Window Rate Limiter (per user or IP)
# ---------------------------------------------------------------------------
class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: Optional[int] = None) -> None:
        settings = get_settings()
        limit = limit_per_minute or settings.rate_limit_per_minute
        now = time.time()
        window_start = now - 60.0
        bucket = self._buckets[key]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit} requests/minute). Please slow down.",
            )
        bucket.append(now)


rate_limiter = RateLimiter()


def enforce_rate_limit(request: Request, user_key: str = "") -> None:
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(user_key or ip)
