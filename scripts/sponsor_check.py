#!/usr/bin/env python3
"""Sponsor smoke test. Standard library only; reads .env itself; NEVER prints a secret.

  python3 scripts/sponsor_check.py all
  python3 scripts/sponsor_check.py keenable
  python3 scripts/sponsor_check.py catalog
  python3 scripts/sponsor_check.py anthropic
  python3 scripts/sponsor_check.py creem                    # checks key + lists products
  python3 scripts/sponsor_check.py creem --create-sandbox   # once: creates a CREEM test store, writes key to .env
  python3 scripts/sponsor_check.py creem --create-product   # once: creates the 50-credit pack (EUR 4.99), writes id to .env
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
UA = "CardScout-hackathon/0.1 (sponsor-check)"


def load_env() -> None:
    if not ENV.exists():
        return
    for line in ENV.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def set_env(key: str, value: str) -> None:
    """Write/replace KEY=value in .env without echoing the value."""
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    lines = [ln for ln in lines if not ln.startswith(f"{key}=")] + [f"{key}={value}"]
    ENV.write_text("\n".join(lines) + "\n")
    os.chmod(ENV, 0o600)
    os.environ[key] = value


def req(method: str, url: str, body: dict | None = None, headers: dict | None = None, timeout: float = 30):
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": UA, **({"Content-Type": "application/json"} if data else {}), **(headers or {})}
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None), time.monotonic() - t0
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), time.monotonic() - t0
        except ValueError:
            return e.code, raw[:200].decode(errors="replace"), time.monotonic() - t0


def mark(ok: bool, name: str, dt: float, info: str) -> bool:
    print(f"{'✓' if ok else '✗'} {name:<34} {dt * 1000:6.0f} ms  {info}")
    return ok


def check_keenable() -> bool:
    key = os.environ.get("KEENABLE_API_KEY", "")
    auth = {"X-API-Key": key} if key else {"X-Keenable-Title": "CardScout"}
    sfx = "" if key else "/public"
    print(f"Keenable ({'key' if key else 'keyless'})")
    st, b, dt = req("POST", f"https://api.keenable.ai/v1/search{sfx}",
                    {"query": '"Charizard ex" 199/165 151 site:ebay.com', "max_results": 5}, auth)
    res = (b or {}).get("results", []) if isinstance(b, dict) else []
    ok1 = mark(st == 200 and bool(res), "search", dt, f"{st} {len(res)} results; first: {res[0]['url'] if res else '-'}")
    url = next((r["url"] for r in res if "/itm/" in r["url"]), None)
    ok2 = False
    if url:
        st, b, dt = req("POST", f"https://api.keenable.ai/v1/fetch{sfx}", {"urls": [url]}, auth, timeout=60)
        r0 = ((b or {}).get("results") or [{}])[0] if isinstance(b, dict) else {}
        ok2 = mark(st == 200 and bool(r0.get("content")), "fetch (stored copy, eBay item)", dt,
                   f"{st} chars={len(r0.get('content') or '')} err={(r0.get('error') or {}).get('code')}")
    return ok1 and ok2


def check_catalog() -> bool:
    print("Pokémon TCG API (catalog)")
    st, b, dt = req("GET", "https://api.pokemontcg.io/v2/cards/sv3pt5-199")
    name = (b or {}).get("data", {}).get("name") if isinstance(b, dict) else None
    return mark(st == 200 and name == "Charizard ex", "get card sv3pt5-199", dt, f"{st} {name}")


def check_anthropic() -> bool:
    print("Anthropic")
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        return mark(False, "ANTHROPIC_API_KEY", 0, "not set in .env")
    model = os.environ.get("ANTHROPIC_MODEL") or "claude-opus-5-5"
    st, b, dt = req("POST", "https://api.anthropic.com/v1/messages",
                    {"model": model, "max_tokens": 64, "messages": [{"role": "user", "content": "Reply with: ok"}]},
                    {"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=60)
    txt = "".join(c.get("text", "") for c in (b or {}).get("content", [])) if isinstance(b, dict) else str(b)[:80]
    return mark(st == 200, f"messages ({model})", dt, f"{st} {txt[:60]!r}")


def check_creem(args: list[str]) -> bool:
    print("CREEM (test mode)")
    base = "https://test-api.creem.io"
    if "--create-sandbox" in args:
        if os.environ.get("CREEM_API_KEY"):
            print("  CREEM_API_KEY already set; not creating another sandbox (one per project).")
        else:
            st, b, dt = req("POST", f"{base}/v1/sandboxes")
            if st in (200, 201) and isinstance(b, dict) and b.get("apiKey"):
                set_env("CREEM_API_KEY", b["apiKey"])
                set_env("CREEM_CLAIM_TOKEN", b["claimToken"])
                mark(True, "create sandbox", dt, f"store={b.get('storeId')} expires={b.get('expiresAt')} "
                     "(key + claim token written to .env; claim at https://creem.io/claim)")
            else:
                return mark(False, "create sandbox", dt, f"{st} {str(b)[:120]}")
    key = os.environ.get("CREEM_API_KEY", "")
    if not key:
        return mark(False, "CREEM_API_KEY", 0, "missing: run with --create-sandbox")
    if not key.startswith("creem_test_"):
        return mark(False, "CREEM_API_KEY", 0, "not a test key: refusing")
    h = {"x-api-key": key}
    if "--create-product" in args and not os.environ.get("CREEM_PRODUCT_CREDITS_SMALL"):
        st, b, dt = req("POST", f"{base}/v1/products", {
            "name": "CardScout research credits (50)", "description": "50 research credits for CardScout reports and deck optimization",
            "price": 499, "currency": "EUR", "billing_type": "onetime"}, h)
        pid = (b or {}).get("id") or ((b or {}).get("product") or {}).get("id") if isinstance(b, dict) else None
        if st in (200, 201) and pid:
            set_env("CREEM_PRODUCT_CREDITS_SMALL", pid)
        mark(bool(pid), "create product (EUR 4.99, 50 credits)", dt, f"{st} id={pid} {'' if pid else str(b)[:160]}")
    st, b, dt = req("GET", f"{base}/v1/products/search", headers=h)
    items = (b or {}).get("items", []) if isinstance(b, dict) else []
    ok = mark(st == 200, "list products", dt, f"{st} {len(items)} products")
    pid = os.environ.get("CREEM_PRODUCT_CREDITS_SMALL")
    if pid:
        st, b, dt = req("POST", f"{base}/v1/checkouts", {"product_id": pid, "request_id": f"check-{int(time.time())}",
                                                         "success_url": "https://example.com/return"}, h)
        ok &= mark(st == 200 and bool((b or {}).get("checkout_url")), "create checkout", dt,
                   f"{st} url={'yes' if isinstance(b, dict) and b.get('checkout_url') else str(b)[:120]}")
    print(f"  webhook secret: {'set' if os.environ.get('CREEM_WEBHOOK_SECRET') else 'MISSING (register endpoint; see docs/sponsors.md)'}")
    return ok


def main() -> int:
    load_env()
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    rest = sys.argv[2:]
    checks = {"keenable": check_keenable, "catalog": check_catalog, "anthropic": check_anthropic,
              "creem": lambda: check_creem(rest)}
    names = list(checks) if which == "all" else [which]
    results = {}
    for n in names:
        try:
            results[n] = checks[n]()
        except Exception as e:  # noqa: BLE001
            results[n] = mark(False, n, 0, f"{type(e).__name__}: {e}")
        print()
    print("SUMMARY:", "  ".join(f"{k}={'✓' if v else '✗'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
