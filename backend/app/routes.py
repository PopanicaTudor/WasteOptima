import re
from datetime import datetime, timezone
from uuid import UUID

import psycopg
from flask import Blueprint, current_app, request

from . import read_queries
from .database import fetch_rows, is_database_connected
from .firebase_authorization import run_read_status

api = Blueprint("api", __name__)
runs_api = Blueprint("runs", __name__, url_prefix="/runs")


@runs_api.before_request
def authorize_runs():
    status = run_read_status(request.headers.get("Authorization", ""),
                             current_app.extensions["firebase_authorization"])
    if status == 200:
        return None
    if status == 401:
        return (*_error("unauthorized", "A valid Firebase ID token is required.", 401),
                {"WWW-Authenticate": "Bearer"})
    if status == 403:
        return _error("forbidden", "This role cannot read simulation runs.", 403)
    return _error("authorization_unavailable", "Authorization is temporarily unavailable.", 503)


@api.get("/health")
def health() -> tuple[dict[str, str], int]:
    connected = is_database_connected(current_app.config["DATABASE_URL"])
    return {
        "status": "ok" if connected else "degraded",
        "service": "wasteoptima-backend",
        "database": "connected" if connected else "disconnected",
    }, 200 if connected else 503


def _error(code: str, message: str, status: int) -> tuple[dict, int]:
    return {"error": {"code": code, "message": message}}, status


@api.errorhandler(psycopg.Error)
def handle_database_error(error: psycopg.Error):
    if isinstance(error, (psycopg.OperationalError, psycopg.InterfaceError)):
        return _error("database_unavailable", "Database is unavailable.", 503)
    return _error("database_error", "Could not read the requested data.", 500)


def _read(query: str, params: tuple = ()) -> list[dict]:
    rows = fetch_rows(current_app.config["DATABASE_URL"], query, params)
    return [
        {key: value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
         if isinstance(value, datetime) else value for key, value in row.items()}
        for row in rows
    ]


@api.get("/gis/platforms")
def platforms():
    return {"data": _read(read_queries.PLATFORMS)}


@api.get("/gis/platforms/<platform_id>")
def platform(platform_id: str):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", platform_id) or int(platform_id) > 2_147_483_647:
        return _error("invalid_id", "Platform ID must be a positive 32-bit integer.", 400)
    rows = _read(read_queries.PLATFORM, (int(platform_id),))
    if not rows:
        return _error("not_found", "Platform not found.", 404)
    return {"data": rows[0]}


@runs_api.get("")
def runs():
    return {"data": _read(read_queries.RUNS)}


def _run_data(run_id: str, query: str, entity_id: str | None = None):
    try:
        identifier = UUID(run_id)
        if str(identifier) != run_id.lower():
            raise ValueError
    except ValueError:
        return _error("invalid_id", "Run ID must be a UUID.", 400)

    rows = _read(query, (identifier,))
    if not rows:
        return _error("not_found", "Simulation run not found.", 404)
    if entity_id is None:
        return {"data": rows[0]}
    return {"data": rows if rows[0][entity_id] is not None else []}


@runs_api.get("/<run_id>")
def run(run_id: str):
    return _run_data(run_id, read_queries.RUN)


@runs_api.get("/<run_id>/containers")
def containers(run_id: str):
    return _run_data(run_id, read_queries.CONTAINERS, "container_id")


@runs_api.get("/<run_id>/vehicles")
def vehicles(run_id: str):
    return _run_data(run_id, read_queries.VEHICLES, "vehicle_id")


@runs_api.get("/<run_id>/routes")
def routes(run_id: str):
    return _run_data(run_id, read_queries.ROUTES, "route_id")


@runs_api.get("/<run_id>/operations")
def operations(run_id: str):
    return _run_data(run_id, read_queries.OPERATIONS, "operation_id")


api.register_blueprint(runs_api)
