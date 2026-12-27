"""Reconcile committed PostgreSQL runs into Firebase RTDB."""

import argparse
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

import firebase_admin
import psycopg
from dotenv import dotenv_values
from firebase_admin import credentials
from google.auth.exceptions import GoogleAuthError

from backend.telemetry.__main__ import PRIVATE, ROOT, runtime_target
from database.hosted.connection import TargetError, connect_hosted, read_only_session, require_backend_tls
from database.hosted.policy import verify_runtime
from database.migrate import MigrationError

from .publisher import MAX_BACKOFF, Synchronizer


LOGGER = logging.getLogger(__name__)
POLL_INTERVAL = 2
_RTDB_URL = re.compile(r"https://[a-z0-9-]+\.(?:firebaseio\.com|(?:[a-z0-9-]+\.)?firebasedatabase\.app)/?")


def _private_file(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if resolved.is_relative_to(ROOT) or not resolved.is_file():
        raise ValueError("Expected a file outside the repository.")
    return resolved


@contextmanager
def publisher_app(profile: Path):
    profile = _private_file(profile)
    if os.getenv("FIREBASE_AUTH_EMULATOR_HOST") or os.getenv("FIREBASE_DATABASE_EMULATOR_HOST"):
        raise ValueError("Emulator overrides are unavailable in the production publisher.")
    publisher = dotenv_values(profile, interpolate=False)
    reader = dotenv_values(_private_file(profile.with_name("firebase.env")), interpolate=False)
    if set(publisher) != {"WASTEOPTIMA_FIREBASE_PUBLISHER_FILE"}:
        raise ValueError("Unexpected Firebase publisher profile entries.")
    publisher_path = Path(publisher["WASTEOPTIMA_FIREBASE_PUBLISHER_FILE"])
    reader_path = Path(reader["WASTEOPTIMA_FIREBASE_ADMIN_FILE"])
    if not publisher_path.is_absolute() or not reader_path.is_absolute():
        raise ValueError("Firebase credential paths must be absolute.")
    publisher_path, reader_path = _private_file(publisher_path), _private_file(reader_path)
    if publisher_path == reader_path:
        raise ValueError("The publisher requires a dedicated Firebase service account.")

    project = reader["WASTEOPTIMA_FIREBASE_PROJECT_ID"]
    database_url = reader["WASTEOPTIMA_FIREBASE_DATABASE_URL"]
    if not project or not _RTDB_URL.fullmatch(database_url or ""):
        raise ValueError("Invalid Firebase project or database URL.")
    reader_metadata = json.loads(reader_path.read_text(encoding="utf-8-sig"))
    if (not isinstance(reader_metadata, dict) or reader_metadata.get("project_id") != project
            or reader_metadata.get("type") != "service_account"
            or not isinstance(reader_metadata.get("client_email"), str) or not reader_metadata["client_email"]):
        raise ValueError("Invalid Firebase authorization service account metadata.")
    reader_email = reader_metadata["client_email"]
    del reader_metadata
    credential = credentials.Certificate(str(publisher_path))
    if (credential.project_id != project or
            credential.service_account_email.casefold() == reader_email.casefold()):
        raise ValueError("The publisher requires a separate service account in the Firebase project.")

    app = firebase_admin.initialize_app(
        credential, {"projectId": project, "databaseURL": database_url, "httpTimeout": 5},
        name="wasteoptima-publisher",
    )
    try:
        yield app
    finally:
        firebase_admin.delete_app(app)


def serve(synchronizer: Synchronizer, target, password: str) -> None:
    delay = 1
    while True:
        try:
            with connect_hosted(target, "runtime-check", password) as connection:
                with connection.transaction():
                    read_only_session(connection)
                    require_backend_tls(connection)
                    verify_runtime(connection)
                while True:
                    synchronizer.tick(connection)
                    delay = 1
                    time.sleep(POLL_INTERVAL)
        except psycopg.Error:
            LOGGER.warning("PostgreSQL projection read failed. Reconnecting in %ss.", delay)
            time.sleep(delay)
            delay = min(delay * 2, MAX_BACKOFF)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-profile", type=Path, default=PRIVATE / "deployment" / "runtime.env")
    parser.add_argument("--publisher-profile", type=Path, default=PRIVATE / "deployment" / "firebase-publisher.env")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for library in ("psycopg", "dotenv", "firebase_admin", "urllib3"):
        logging.getLogger(library).setLevel(logging.CRITICAL + 1)
    try:
        target, password = runtime_target(_private_file(args.runtime_profile))
        with publisher_app(args.publisher_profile) as firebase_app:
            LOGGER.info("Starting the PostgreSQL to RTDB publisher.")
            serve(Synchronizer(firebase_app), target, password)
    except KeyboardInterrupt:
        LOGGER.info("Publisher stopped.")
        return 130
    except (OSError, ValueError, KeyError, TypeError, GoogleAuthError, TargetError, MigrationError):
        LOGGER.error("Publisher stopped. Verify the private publisher and runtime profiles and the migration status.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
