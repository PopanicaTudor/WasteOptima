from flask import Blueprint, current_app

from .database import is_database_connected

api = Blueprint("api", __name__)


@api.get("/health")
def health() -> tuple[dict[str, str], int]:
    connected = is_database_connected(current_app.config["DATABASE_URL"])
    return {
        "status": "ok" if connected else "degraded",
        "service": "wasteoptima-backend",
        "database": "connected" if connected else "disconnected",
    }, 200 if connected else 503
