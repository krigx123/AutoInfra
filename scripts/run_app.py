"""
Start the AutoInfra API (FastAPI on :8000) and web app (Next.js on :3000) together.

    python scripts/run_app.py            # development servers with reload
    python scripts/run_app.py --prod     # next build + next start

Works on Windows and Linux. Ctrl+C stops both. Installs web dependencies on first run.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
WIN = os.name == "nt"


def venv_python() -> str:
    cand = ROOT / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")
    return str(cand) if cand.exists() else sys.executable


def npm() -> str:
    exe = shutil.which("npm.cmd" if WIN else "npm")
    if not exe:
        sys.exit("[run_app] npm not found. Install Node.js 20 or newer from nodejs.org.")
    return exe


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prod", action="store_true", help="build and serve the production web app")
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--web-port", type=int, default=3000)
    ap.add_argument("--db-name", help="use another PostgreSQL database, e.g. autoinfra_replay for the live replay")
    args = ap.parse_args()

    if not (WEB / "node_modules").exists():
        print("[run_app] Installing web dependencies (first run)")
        subprocess.check_call([npm(), "install", "--no-audit", "--no-fund"], cwd=WEB)
    if args.prod:
        subprocess.check_call([npm(), "run", "build"], cwd=WEB)

    env = {**os.environ, "AUTOINFRA_API_URL": f"http://127.0.0.1:{args.api_port}"}
    if args.db_name:
        env["DB_NAME"] = args.db_name
        print(f"[run_app] API uses database {args.db_name}")
    api_cmd = [venv_python(), "-m", "uvicorn", "api.main:app", "--port", str(args.api_port)]
    if not args.prod:
        api_cmd.append("--reload")
    web_cmd = [npm(), "run", "start" if args.prod else "dev", "--", "-p", str(args.web_port)]

    flags = subprocess.CREATE_NEW_PROCESS_GROUP if WIN else 0
    procs = [
        subprocess.Popen(api_cmd, cwd=ROOT, env=env, creationflags=flags),
        subprocess.Popen(web_cmd, cwd=WEB, env=env, creationflags=flags),
    ]
    print(f"[run_app] API  http://localhost:{args.api_port}/docs")
    print(f"[run_app] Web  http://localhost:{args.web_port}")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.send_signal(signal.CTRL_BREAK_EVENT if WIN else signal.SIGINT)
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
    codes = [p.returncode for p in procs]
    sys.exit(0 if all(c in (0, None, -2, 130) for c in codes) else 1)


if __name__ == "__main__":
    main()
