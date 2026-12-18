"""Browser tests for the Next.js frontend (replaces the Streamlit AppTest page tests).

Runs web/tests/pages.spec.ts with Playwright. The suite starts its own API and web server against
the PostgreSQL configured in .env, renders every route (landing page plus the eight app pages),
generates a cited incident report and records a technician sign-off.

Set E2E_BASE_URL to reuse servers that are already running, and PLAYWRIGHT_CHROMIUM_PATH to use a
Chromium that is already installed. Needs Node.js and `npm ci` in web/.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "web"


def test_web_pages_render_report_and_signoff():
    npx = shutil.which("npx")
    if npx is None:
        pytest.skip("Node.js is not installed, so the web frontend cannot be tested (install Node 20+).")
    assert (WEB / "node_modules").is_dir(), "Run `npm ci` in web/ (python scripts/run_app.py does this on first run)."
    env = {**os.environ, "PYTHON": os.environ.get("PYTHON", sys.executable)}
    proc = subprocess.run(
        [npx, "playwright", "test", "--reporter=line"],
        cwd=WEB, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
    )
    assert proc.returncode == 0, f"Playwright failed:\n{(proc.stdout or '')[-6000:]}\n{(proc.stderr or '')[-3000:]}"
