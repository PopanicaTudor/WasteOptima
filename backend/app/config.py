import os
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_config() -> dict[str, str | int | bool | None]:
    load_dotenv(ENV_FILE)
    debug = os.getenv("FLASK_DEBUG", "0").strip().lower() in {"1", "true", "yes", "on"}
    return {
        "DATABASE_URL": os.getenv("DATABASE_URL"),
        "FIREBASE_PROJECT_ID": os.getenv("FIREBASE_PROJECT_ID"),
        "FIREBASE_DATABASE_URL": os.getenv("FIREBASE_DATABASE_URL"),
        "FIREBASE_ADMIN_CREDENTIALS_FILE": os.getenv("FIREBASE_ADMIN_CREDENTIALS_FILE"),
        "HOST": os.getenv("FLASK_HOST", "127.0.0.1"),
        "PORT": int(os.getenv("FLASK_PORT", "5000")),
        "DEBUG": debug,
    }
