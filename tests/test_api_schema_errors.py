"""A database behind the code's migrations answers 503 with the fix, not a 500 stack trace."""

from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

from api.main import app


class UndefinedTable(Exception):
    pass


def test_missing_table_gives_503_with_the_command_to_run():
    err = ProgrammingError("SELECT 1 FROM notifications", {}, UndefinedTable('relation "notifications" does not exist'))
    with mock.patch("services.notification_service.list_notifications", side_effect=err):
        r = TestClient(app).get("/notifications")
    assert r.status_code == 503
    body = r.json()
    assert body["code"] == "schema_out_of_date" and "alembic upgrade head" in body["detail"]
