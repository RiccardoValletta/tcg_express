import os
import sys
import tempfile
from pathlib import Path

# Configure BEFORE importing the app: fixture mode, throwaway SQLite DB, no real secrets.
_tmp = tempfile.mkdtemp(prefix="cardscout-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["USE_MOCKS"] = "true"
os.environ["PRELOAD_CARD_IMAGES"] = "0"  # no image downloads in tests (R-11a)
os.environ["SUPABASE_JWT_SECRET"] = ""
os.environ["CREEM_WEBHOOK_SECRET"] = "whsec_test_secret"
os.environ["CREEM_API_KEY"] = ""
os.environ["SIGNUP_BONUS_CREDITS"] = "0"
os.environ["FREE_DAILY_SEARCHES"] = "1000"
os.environ["PAY_PER_REPORT"] = "false"  # tests opt in per test (test_billing.py)
os.environ["CREEM_PRODUCT_OPTIMIZATION"] = ""
os.environ["CREEM_PRODUCT_SUBSCRIPTION"] = ""
os.environ["MOCK_PAYMENTS"] = "true"  # .env may set false for run.py --mock --creem
os.environ["WINDOW_TOKENS"] = "60"
os.environ["WINDOW_HOURS"] = "5"
os.environ["DEV_TOKENS"] = ""  # dev overrides off unless a test opts in (.env may set them)
os.environ["DEV_PRO"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app.db import init_db  # noqa: E402

init_db()


@pytest.fixture(autouse=True)
def _synthetic_fixtures_only(monkeypatch, tmp_path):
    """Tests run on the synthetic demo fixtures, whether or not a captured live replay (replay_deck.json, B-10a)
    exists in the checkout. Replay behavior is tested explicitly in test_replay.py."""
    from app.agent import runner
    monkeypatch.setattr(runner, "REPLAY", tmp_path / "no_replay.json")


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app.agent import runner
    from app.main import app

    # run research synchronously so tests are deterministic
    monkeypatch.setattr(runner, "submit", lambda job_id, sf=None: runner.run_job(job_id, sf))
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def grant_credits():
    from app.db import session_scope
    from app.models.orm import User
    from app.services import credits
    from sqlalchemy import select

    def _grant(user: str, amount: int, key: str):
        with session_scope() as s:
            u = s.execute(select(User).where(User.auth_subject == f"dev:{user}")).scalar_one_or_none()
            if u is None:
                u = User(auth_subject=f"dev:{user}")
                s.add(u)
                s.flush()
            credits.grant(s, u.id, amount, key=key)
            return u.id

    return _grant
