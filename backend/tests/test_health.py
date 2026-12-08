import logging
from unittest.mock import patch

import psycopg
import pytest

from backend.app import create_app

TEST_DATABASE_URL = "postgresql://test:test@db.invalid:5432/test?sslmode=require"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("FLASK_HOST", "127.0.0.1")
    monkeypatch.setenv("FLASK_PORT", "5000")
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_health_returns_ok_when_database_is_connected(client):
    with patch("backend.app.database.psycopg.connect") as connect:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "service": "wasteoptima-backend",
        "database": "connected",
    }
    connect.assert_called_once_with(TEST_DATABASE_URL, connect_timeout=5, autocommit=True)
    connection_context = connect.return_value
    connection_context.__enter__.return_value.execute.assert_called_once_with("SELECT 1")
    connection_context.__exit__.assert_called_once_with(None, None, None)


@pytest.mark.parametrize("failure_stage", ["connect", "query"])
def test_health_hides_database_error_details(client, caplog, failure_stage):
    error_detail = "Internal PostgreSQL error with a synthetic secret"

    def fail(*args, **kwargs):
        logging.getLogger("psycopg").warning(error_detail)
        raise psycopg.OperationalError(error_detail)

    with patch("backend.app.database.psycopg.connect") as connect:
        if failure_stage == "connect":
            connect.side_effect = fail
        else:
            connection = connect.return_value.__enter__.return_value
            connection.execute.side_effect = fail
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.get_json() == {
        "status": "degraded",
        "service": "wasteoptima-backend",
        "database": "disconnected",
    }
    assert error_detail not in caplog.text


def test_health_returns_degraded_when_database_url_is_missing(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    with patch("backend.app.database.psycopg.connect") as connect:
        response = create_app().test_client().get("/api/v1/health")

    assert response.status_code == 503
    connect.assert_not_called()
