"""FastAPI app. Run: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000`. Owner: Riccardo."""
from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .api import card_images
from .api.routes import router
from .config import settings
from .db import init_db

app = FastAPI(title="TCG Express API", version="0.1.0",
              description="Buyer-side purchasing intelligence for trading cards. Contract: docs/contracts.md")
app.add_middleware(CORSMiddleware, allow_origins=settings.frontend_origins, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.on_event("startup")
def _startup() -> None:
    init_db()
    # R-11a: warm the card image cache in the background (demo cards, newest sets, top chase cards); 0 = off
    card_images.start_background_preload(int(os.environ.get("PRELOAD_CARD_IMAGES", "1000") or 0))


@app.exception_handler(HTTPException)
async def _http_error(_req: Request, exc: HTTPException):
    body = exc.detail if isinstance(exc.detail, dict) else {"error": "http_error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=body)


@app.exception_handler(RequestValidationError)
async def _validation_error(_req: Request, exc: RequestValidationError):
    # `ctx` can hold the raw exception of a custom validator (not JSON): keep the readable message, drop the object
    errors = [{k: v for k, v in e.items() if k != "ctx"} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "validation_error", "message": "invalid request",
                                                  "details": {"errors": jsonable_encoder(errors)}})


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.is_dir():  # local web app, same origin as the API (Lovable skipped, see JUDGING_LOG)
    app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="app")


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/app/landing.html" if FRONTEND_DIR.is_dir() else "/docs")  # landing (J-26) → flow


@app.get("/health")
def health():
    return {"ok": True, "use_mocks": settings.use_mocks,
            "keenable": "key" if settings.keenable_api_key else "keyless",
            "creem": "configured" if settings.creem_api_key else "missing",
            "creem_mode": "live" if settings.creem_allow_live else "test",
            "llm_model": settings.anthropic_model}
