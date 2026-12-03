"""Runs the frontend's Node tests (frontend/tests/*.test.js) as part of `pytest -q` (R-06a). Skipped without node."""
import shutil
import subprocess
from pathlib import Path

import pytest

TESTS = sorted((Path(__file__).resolve().parents[2] / "frontend" / "tests").glob("*.test.js"))


@pytest.mark.parametrize("js", TESTS, ids=[p.name for p in TESTS])
def test_frontend_js(js):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    r = subprocess.run(["node", str(js)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
