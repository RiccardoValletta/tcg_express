"""Auth + rate limiting. Owner: Riccardo.

- SUPABASE_JWT_SECRET set: `Authorization: Bearer <Supabase access token>` (HS256, aud "authenticated"), sub -> user.
- Not set (local dev / demo): `X-Demo-User: <name>` header, default "demo". Clearly dev-only.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session
from ..models.orm import User
from ..services import credits


def _subject(authorization: str | None, x_demo_user: str | None) -> str:
    if settings.supabase_jwt_secret:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, {"error": "unauthorized", "message": "missing bearer token"})
        import jwt  # PyJWT

        try:
            claims = jwt.decode(authorization[7:], settings.supabase_jwt_secret, algorithms=["HS256"],
                                audience="authenticated")
        except jwt.PyJWTError as e:
            raise HTTPException(401, {"error": "unauthorized", "message": f"invalid token: {type(e).__name__}"})
        return f"supabase:{claims['sub']}"
    name = (x_demo_user or "demo").strip()[:64] or "demo"
    return f"dev:{name}"


def current_user(
    authorization: str | None = Header(None),
    x_demo_user: str | None = Header(None),
    s: Session = Depends(get_session),
) -> User:
    sub = _subject(authorization, x_demo_user)
    u = s.execute(select(User).where(User.auth_subject == sub)).scalar_one_or_none()
    if u is None:
        u = User(auth_subject=sub)
        s.add(u)
        s.flush()
        if settings.signup_bonus_credits > 0:
            credits.grant(s, u.id, settings.signup_bonus_credits, key=f"signup-bonus:{u.id}", note="signup bonus")
    # Release the SQLite write lock (BEGIN IMMEDIATE) now: handlers may make slow network calls and must not
    # block the research worker or other requests meanwhile. Later queries open a new transaction lazily.
    s.commit()
    return u


class RateLimiter:
    """In-process sliding window per (user/ip, bucket). Good enough for one container (ADR-002)."""

    def __init__(self):
        self.hits: dict[tuple, deque] = defaultdict(deque)

    def check(self, key: tuple, limit: int, window_s: float) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > window_s:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, {"error": "rate_limited", "message": f"max {limit} requests per {int(window_s)}s"})
        q.append(now)


limiter = RateLimiter()


def rate_limit(bucket: str, limit: int, window_s: float):
    def dep(request: Request):
        ip = request.client.host if request.client else "?"
        limiter.check((bucket, request.headers.get("x-demo-user") or request.headers.get("authorization") or ip),
                      limit, window_s)

    return dep
