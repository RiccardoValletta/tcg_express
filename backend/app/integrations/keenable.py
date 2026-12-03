"""Keenable adapter: web search + page fetch (owner: Bassel).

Verified 2026-12-03 (docs/sponsors.md):
- Keyless: POST /v1/search/public and /v1/fetch/public with header X-Keenable-Title (else 400). 1000 req/h, 10 req/s per IP.
- Keyed:   POST /v1/search and /v1/fetch with X-API-Key.
- Search body {query, max_results (1-50), snippet_max_length (180-10000), mode}; operators: site:a OR site:b, -site:x.
  Results: {title, url, snippet?, acquired_at?, published_at?}.
- Fetch body {urls: [...] (<=10 keyless, <=20 keyed), retrieval: {max_age_hours}, content: {prompt}}.
  Per-URL error object instead of content, e.g. code "target_blocked" (eBay, Cardmarket block live reads).
  Omitting max_age_hours returns Keenable's stored copy, which works for eBay item pages.
- 402 = out of credits: never retry. 429: wait Retry-After then retry.
"""
from __future__ import annotations

import time
from typing import Any

import httpx

from ..config import USER_AGENT, settings


class KeenableError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"keenable {status}: {message}")
        self.status = status


def _client() -> httpx.Client:
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if settings.keenable_api_key:
        headers["X-API-Key"] = settings.keenable_api_key
    else:
        headers["X-Keenable-Title"] = settings.keenable_app_title
    return httpx.Client(base_url=settings.keenable_base_url, headers=headers, timeout=settings.http_timeout_s)


def _path(kind: str) -> str:
    return f"/v1/{kind}" if settings.keenable_api_key else f"/v1/{kind}/public"


def _post(kind: str, body: dict, max_retries: int = 2) -> dict:
    with _client() as c:
        for attempt in range(max_retries + 1):
            r = c.post(_path(kind), json=body)
            if r.status_code == 429 and attempt < max_retries:
                time.sleep(min(float(r.headers.get("Retry-After", "2")), 10.0))
                continue
            if r.status_code >= 500 and attempt < max_retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise KeenableError(r.status_code, r.text[:300])
            return r.json()
    raise KeenableError(429, "rate limited")  # pragma: no cover


def search(query: str, max_results: int = 10, snippet_max_length: int = 400, mode: str = "pro",
           exclude_domains: list[str] | None = None, query_time: str | None = None) -> list[dict[str, Any]]:
    """Ranked results: [{title, url, snippet|None, acquired_at|None, published_at|None}].

    exclude_domains: hosts (or public suffixes like ".co.uk") never returned.
    query_time: search the web as it stood at that moment (Keenable time machine); None = now.
    """
    body: dict[str, Any] = {"query": query, "max_results": max_results,
                            "snippet_max_length": snippet_max_length, "mode": mode}
    if exclude_domains:
        body["exclude_domains"] = sorted(set(exclude_domains))
    if query_time:
        body["query_time"] = query_time
    data = _post("search", body)
    return [
        {
            "title": r.get("title"),
            "url": r.get("url"),
            "snippet": r.get("snippet"),
            "acquired_at": r.get("acquired_at"),
            "published_at": r.get("published_at"),
        }
        for r in data.get("results", [])
    ]


def fetch(urls: list[str], max_age_hours: int | None = None) -> list[dict[str, Any]]:
    """[{url, title, content|None, error: {code, message}|None}]. max_age_hours=None -> stored copy allowed."""
    body: dict[str, Any] = {"urls": urls[: (20 if settings.keenable_api_key else 10)]}
    if max_age_hours is not None:
        body["retrieval"] = {"max_age_hours": max_age_hours}
    try:
        data = _post("fetch", body)
    except KeenableError as e:
        # When every URL fails with the same 4xx the whole call fails (docs) -> report per URL.
        if e.status in (400, 401, 403):
            return [{"url": u, "title": None, "content": None,
                     "error": {"code": f"http_{e.status}", "message": str(e)}} for u in urls]
        raise
    out = []
    for r in data.get("results", []):
        err = r.get("error")
        out.append({
            "url": r.get("url"),
            "title": r.get("title"),
            "content": None if err else r.get("content"),
            "error": ({"code": err.get("code"), "message": err.get("message")} if isinstance(err, dict) else None),
        })
    return out
