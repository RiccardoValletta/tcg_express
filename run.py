#!/usr/bin/env python3
"""Run TCG Express (formerly CardScout) locally. Works on Linux, macOS and Windows (standard library only, Python 3.11+).

  python run.py                 # live mode per .env: venv + deps (if needed) -> API + web app on :8000
  python run.py --mock          # offline replay (USE_MOCKS=true, separate SQLite DB, mock checkout)
  python run.py --creem         # also start `creem listen` to forward CREEM test webhooks to this server
  python run.py --mock --creem  # replay data, but REAL CREEM test checkouts + webhook (MOCK_PAYMENTS=false)
  python run.py --test          # run the backend test suite and exit
  python run.py --port 8001 --open --reload

Windows: use `py run.py` if `python` is not on PATH. Never prints secret values.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
VENV = ROOT / ".venv"
REQS = BACKEND / "requirements.txt"
STAMP = VENV / ".requirements.sha256"
WINDOWS = os.name == "nt"


def say(msg: str) -> None:
    print(f"[run] {msg}", flush=True)


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")


def ensure_venv(skip_install: bool) -> Path:
    if sys.version_info < (3, 11):
        sys.exit(f"[run] Python 3.11+ required (this is {sys.version.split()[0]})")
    py = venv_python()
    if not py.exists():
        say(f"creating virtualenv in {VENV.name}/")
        venv.EnvBuilder(with_pip=True).create(VENV)
    digest = hashlib.sha256(REQS.read_bytes()).hexdigest()
    if skip_install or (STAMP.exists() and STAMP.read_text().strip() == digest):
        return py
    say("installing backend/requirements.txt (first run or requirements changed)")
    subprocess.run([str(py), "-m", "pip", "install", "-q", "--upgrade", "pip"], check=False, env=clean_env())
    subprocess.run([str(py), "-m", "pip", "install", "-q", "-r", str(REQS)], check=True, env=clean_env())
    STAMP.write_text(digest)
    return py


def read_env_file() -> dict[str, str]:
    env_file = ROOT / ".env"
    if not env_file.exists():
        example = ROOT / ".env.example"
        if example.exists():
            shutil.copy(example, env_file)
            say("created .env from .env.example; fill in keys there (see docs/sponsors.md)")
    out: dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def clean_env() -> dict[str, str]:
    env = dict(os.environ)
    # A global PYTHONPATH (e.g. ROS) leaks foreign packages and pytest plugins into the venv.
    env.pop("PYTHONPATH", None)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env.setdefault("PYTHONUTF8", "1")
    return env


def status_line(dotenv: dict[str, str], mock: bool) -> None:
    def state(k: str) -> str:
        return "set" if (os.environ.get(k) or dotenv.get(k)) else "missing"
    key = os.environ.get("CREEM_API_KEY") or dotenv.get("CREEM_API_KEY", "")
    creem = "missing" if not key else ("test key" if key.startswith("creem_test_") else "NOT a test key (will be refused)")
    say(f"mode: {'MOCK / offline replay' if mock else 'live (per .env)'}")
    if not mock:
        say(f"CREEM_API_KEY: {creem} · CREEM_PRODUCT_CREDITS_SMALL: {state('CREEM_PRODUCT_CREDITS_SMALL')} · "
            f"CREEM_WEBHOOK_SECRET: {state('CREEM_WEBHOOK_SECRET')}")
        claude = state("ANTHROPIC_API_KEY")
        if claude == "missing" and (Path.home() / ".config" / "anthropic" / "credentials").exists():
            claude = "not in .env, using your local Anthropic login (~/.config/anthropic)"
        elif claude == "missing":
            claude = "missing (listing extraction falls back to labeled fixtures)"
        say(f"Claude: {claude} · "
            f"KEENABLE_API_KEY: {state('KEENABLE_API_KEY')} (missing = keyless)")


LISTENER_NAME = "CardScout run.py listener"
LISTENER_EVENTS = ["checkout.completed", "subscription.active", "subscription.paid", "subscription.canceled",
                   "subscription.expired", "subscription.update"]


def _creem_json(creem: str, *args: str):
    r = subprocess.run([creem, *args, "--environment", "test", "--json"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def creem_listener(creem: str, dotenv: dict[str, str]) -> tuple[str, str] | None:
    """J-37: one FIXED CLI-mode webhook endpoint for `creem listen --webhook <id>`, and its signing secret.
    A plain `creem listen` creates a temporary endpoint with a NEW secret on every start, which no longer matches
    CREEM_WEBHOOK_SECRET in .env, so the server rejected every webhook. Here the server gets the endpoint's own
    secret, so the two can't drift. CREEM_WEBHOOK_ID in .env pins the endpoint; else it is found (or created) by
    name. Returns (webhook_id, secret) or None. Never prints the secret."""
    wid = os.environ.get("CREEM_WEBHOOK_ID") or dotenv.get("CREEM_WEBHOOK_ID")
    if not wid:
        found = _creem_json(creem, "webhooks", "list")
        items = found if isinstance(found, list) else (found or {}).get("items") or (found or {}).get("data") or []
        wid = next((w.get("id") for w in items if w.get("name") == LISTENER_NAME and w.get("status") == "enabled"), None)
    if not wid:
        made = _creem_json(creem, "webhooks", "create", "--name", LISTENER_NAME, "--delivery-mode", "cli",
                           "--url", "creem-cli://listen", *[a for e in LISTENER_EVENTS for a in ("--event", e)])
        wid = (made or {}).get("id")
    if not wid:
        return None
    got = _creem_json(creem, "webhooks", "secret", wid) or {}
    secret = got.get("secret") if isinstance(got, dict) else None
    secret = secret or next((v for v in (got.values() if isinstance(got, dict) else []) if isinstance(v, str)
                             and v.startswith("whsec_")), None)
    return (wid, secret) if secret else None


def creem_cli_key_matches(dotenv: dict[str, str]) -> bool | None:
    """The CLI must be logged in to the same CREEM store as CREEM_API_KEY (else it forwards another store's events)."""
    try:
        cli = json.loads((Path.home() / ".creem" / "config.json").read_text()).get("api_key")
    except (OSError, ValueError):
        return None
    key = os.environ.get("CREEM_API_KEY") or dotenv.get("CREEM_API_KEY", "")
    return bool(cli) and cli == key


def wait_until_up(url: str, timeout: float = 60) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    return False


def stop(p: subprocess.Popen | None) -> None:
    if p is None or p.poll() is not None:
        return
    try:
        if WINDOWS:
            p.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            p.terminate()
        p.wait(timeout=8)
    except Exception:  # noqa: BLE001
        p.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description="Run TCG Express locally (API + web app).")
    ap.add_argument("--mock", action="store_true", help="offline replay: USE_MOCKS=true, fixtures, mock checkout")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to expose on your LAN")
    ap.add_argument("--reload", action="store_true", help="auto-reload on code changes (development)")
    ap.add_argument("--open", action="store_true", help="open the web app in your browser")
    ap.add_argument("--creem", action="store_true", help="also run `creem listen` (CREEM CLI) to forward test webhooks")
    ap.add_argument("--test", action="store_true", help="run `pytest -q` in backend/ and exit")
    ap.add_argument("--no-install", action="store_true", help="skip the dependency check")
    args = ap.parse_args()

    py = ensure_venv(args.no_install)
    dotenv = read_env_file()
    env = clean_env()

    if args.test:
        say("running backend tests")
        return subprocess.run([str(py), "-m", "pytest", "-q"], cwd=BACKEND, env=env).returncode

    if args.mock:
        env["USE_MOCKS"] = "true"
        if not (os.environ.get("FREE_DAILY_SEARCHES") or dotenv.get("FREE_DAILY_SEARCHES")):
            env["FREE_DAILY_SEARCHES"] = "1000"  # search-as-you-type on the demo catalog
        if not (os.environ.get("SIGNUP_BONUS_CREDITS") or dotenv.get("SIGNUP_BONUS_CREDITS")):
            env["SIGNUP_BONUS_CREDITS"] = "100"  # demo users start with tokens (D-14), so research runs out of the box
        if not (os.environ.get("DATABASE_URL") or dotenv.get("DATABASE_URL")):
            env["DATABASE_URL"] = "sqlite:///./cardscout_mock.db"  # keep replay data out of the live DB
        if args.creem:  # replay research, real CREEM test-mode payments through the signed webhook
            env["MOCK_PAYMENTS"] = "false"
    else:
        env.setdefault("USE_MOCKS", dotenv.get("USE_MOCKS") or "false")
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    if not (os.environ.get("PUBLIC_BASE_URL") or dotenv.get("PUBLIC_BASE_URL")):
        env["PUBLIC_BASE_URL"] = url  # CREEM success_url + mock checkout links point back here
    status_line(dotenv, args.mock)
    if args.mock and args.creem:
        say("payments: REAL CREEM test mode (MOCK_PAYMENTS=false): pay with card 4111 1111 1111 1111")

    listen_cmd = None
    if args.creem:  # J-37: set up the webhook listener BEFORE the server starts, so both use the same secret
        if not (creem := shutil.which("creem")):
            say("CREEM CLI not found: npm install -g @creem_io/cli, then `creem login` (test key)")
        else:
            if creem_cli_key_matches(dotenv) is False:
                say("WARNING: the CREEM CLI is logged in with a different key than CREEM_API_KEY in .env "
                    "(another store?): run `creem login` with the same test key")
            got = creem_listener(creem, dotenv)
            if got:
                wid, secret = got
                env["CREEM_WEBHOOK_SECRET"] = secret  # the endpoint's own secret wins over .env (never printed)
                say(f"CREEM webhooks: fixed endpoint {wid} (signing secret loaded from CREEM, not from .env)")
                listen_cmd = [creem, "listen", "--webhook", wid, "--forward-to", f"{url}/v1/webhooks/creem"]
            else:
                say("could not set up the fixed CREEM webhook endpoint; falling back to a temporary one. "
                    "If it prints a NEW signing secret, put it in .env as CREEM_WEBHOOK_SECRET and restart")
                listen_cmd = [creem, "listen", "--forward-to", f"{url}/v1/webhooks/creem", "--events", "checkout.completed"]

    popen_kw: dict = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {}
    cmd = [str(py), "-m", "uvicorn", "app.main:app", "--host", args.host, "--port", str(args.port)]
    if args.reload:
        cmd.append("--reload")
    server = subprocess.Popen(cmd, cwd=BACKEND, env=env, **popen_kw)
    listener = None
    try:
        if not wait_until_up(url):
            say("server did not come up; see the log above")
            return 1
        say(f"web app: {url}/   ·   new demo flow: {url}/app/flow.html   ·   API docs: {url}/docs")
        if listen_cmd:
            say("starting `creem listen` (forwards CREEM test webhooks to this server)")
            listener = subprocess.Popen(listen_cmd, env=env, **popen_kw)
        if args.open:
            threading.Timer(0.5, lambda: webbrowser.open(url + "/")).start()
        say("press Ctrl+C to stop")
        return server.wait()
    except KeyboardInterrupt:
        say("stopping")
        return 0
    finally:
        stop(listener)
        stop(server)


if __name__ == "__main__":
    sys.exit(main())
