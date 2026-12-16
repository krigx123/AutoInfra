"""Accounts for the browser tests (web/tests): `create` prints JSON credentials, `delete` removes them.

Passwords are random per run and exist only in web/tests/.auth/ (gitignored) while the tests run.
"""
from __future__ import annotations

import json
import secrets
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def create() -> dict:
    from auth import service

    tag = uuid.uuid4().hex[:8]
    out = {}
    for role, assets in (("ADMIN", []), ("ENGINEER", []), ("TECHNICIAN", ["BRG-01"])):
        pw = f"E2e-{secrets.token_urlsafe(14)}9"
        u = service.create_user(f"E2E {role.title()} {tag}", f"e2e-{role.lower()}-{tag}@autoinfra.test", pw, role, assets)
        out[role.lower()] = {"user_id": u.user_id, "email": u.email, "password": pw, "full_name": u.full_name}
    return out


def delete(path: str) -> int:
    from sqlalchemy import delete as sql_delete

    from database.connection import get_session
    from database.models.models import User

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = [uuid.UUID(v["user_id"]) for v in data.values() if isinstance(v, dict) and "user_id" in v]
    ids += [uuid.UUID(i) for i in data.get("extra_user_ids", [])]
    emails = data.get("extra_emails", [])
    with get_session() as s:
        n = s.execute(sql_delete(User).where(User.user_id.in_(ids))).rowcount
        if emails:
            n += s.execute(sql_delete(User).where(User.email.in_(emails))).rowcount
        s.commit()
    return n


if __name__ == "__main__":
    if sys.argv[1:2] == ["create"]:
        print(json.dumps(create()))
    elif sys.argv[1:2] == ["delete"] and len(sys.argv) == 3:
        print(json.dumps({"deleted": delete(sys.argv[2])}))
    else:
        raise SystemExit("usage: e2e_users.py create | delete <users.json>")
