import base64
import hashlib
import json
import os
import time

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import cache, supabase_client
from .repositories import profiles
from .schemas.profile import ProfileOut

bearer_scheme = HTTPBearer(auto_error=False)

# The logged-in user, as seen by route functions: id, email, full_name, entry_number, role.
CurrentUser = ProfileOut


# How long a verified login is remembered, so a page that makes several calls does not ask Supabase
# "who is this?" every time. A role change or a revoked session takes at most this long to be noticed.
# Set AUTH_CACHE_SECONDS=0 to turn it off.
AUTH_CACHE_SECONDS = float(os.getenv("AUTH_CACHE_SECONDS", "60"))


def _token_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # never keep the raw token in memory longer than needed


def _seconds_until_expiry(token: str) -> float:
    """Seconds left on the token (read from its payload; it was already verified by Supabase)."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"]) - time.time()
    except Exception:
        return AUTH_CACHE_SECONDS


def forget_session(token: str | None = None) -> None:
    """Drop one remembered login (logout) or all of them (a role was changed)."""
    if token:
        cache.sessions.delete(_token_key(token))
    else:
        cache.sessions.clear()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> CurrentUser:
    """Verify the access token sent as `Authorization: Bearer <token>`
    and load the caller's profile (including role) from the database.

    Put this on every route that needs a logged-in user."""
    admin = supabase_client.admin()  # 503 if the service role key is missing

    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated.")

    token = credentials.credentials
    if AUTH_CACHE_SECONDS > 0:
        remembered = cache.sessions.get(_token_key(token))
        if remembered is not None:
            return remembered

    try:
        user_response = admin.auth.get_user(credentials.credentials)
        user = user_response.user if user_response else None
    except Exception:
        user = None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token.")

    row = profiles.get_by_id(user.id)
    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Profile not found.")

    current = CurrentUser(
        id=row.id,
        email=user.email,
        full_name=row.full_name,
        entry_number=row.entry_number,
        role=row.role,
    )
    if AUTH_CACHE_SECONDS > 0:
        cache.sessions.set(_token_key(token), current, min(AUTH_CACHE_SECONDS, _seconds_until_expiry(token)))
    return current


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Use as a dependency on any admin-only route."""
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required.")
    return user
