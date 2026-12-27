"""Apply run projections with Firebase transactions and bounded retry scheduling."""

import logging
import re
import time
from uuid import UUID

from firebase_admin import db, exceptions
from google.auth.exceptions import GoogleAuthError
from requests.exceptions import RequestException

from .projection import SCHEMA_VERSION, read_run, read_versions


LOGGER = logging.getLogger(__name__)
MAX_BACKOFF = 30
_VERSION_TEXT = re.compile(r"(?:0|[1-9][0-9]{0,18})")


class ProjectionConflict(ValueError):
    """The remote run cannot safely be replaced."""


class _Unchanged(Exception):
    """Abort the transaction before a redundant write."""


def _version(data: dict, run_id: UUID) -> int:
    if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
            or data["schema_version"] != SCHEMA_VERSION or data.get("run_id") != str(run_id)):
        raise ProjectionConflict("unexpected run identity or schema")
    value = data.get("state_version")
    if not isinstance(value, str) or not _VERSION_TEXT.fullmatch(value) or int(value) > 2**63 - 1:
        raise ProjectionConflict("invalid state_version")
    return int(value)


def _same_data(left, right) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_same_data(left[key], right[key]) for key in left)
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    return left == right


def publish_run(firebase_app, run_id: UUID, projection: dict) -> str:
    if not isinstance(run_id, UUID):
        raise TypeError("Expected a PostgreSQL run UUID.")
    version = _version(projection, run_id)

    def update(current):
        if current is None:
            return projection
        remote_version = _version(current, run_id)
        if remote_version > version:
            raise ProjectionConflict("remote version is newer")
        if remote_version == version:
            if not _same_data(current, projection):
                raise ProjectionConflict("equal version has different data")
            raise _Unchanged
        return projection

    try:
        db.reference(f"/runs/{run_id}", app=firebase_app).transaction(update)
    except _Unchanged:
        return "unchanged"
    return "published"


class Synchronizer:
    def __init__(self, firebase_app, *, clock=time.monotonic):
        self.firebase_app = firebase_app
        self.clock = clock
        self.synced: dict[UUID, int] = {}
        self.pending: dict[UUID, tuple[float, int]] = {}

    def tick(self, connection) -> None:
        versions = read_versions(connection)
        # PostgreSQL is the durable queue. At startup synced is empty, so every persisted run is checked.
        self.synced = {run_id: version for run_id, version in self.synced.items() if run_id in versions}
        self.pending = {
            run_id: self.pending.get(run_id, (0, 1))
            for run_id, version in versions.items() if self.synced.get(run_id) != version
        }
        for run_id, (ready_at, delay) in list(self.pending.items()):
            if self.clock() < ready_at:
                continue
            projection = read_run(connection, run_id)
            if projection is None:
                self.pending.pop(run_id)
                continue
            try:
                publish_run(self.firebase_app, run_id, projection)
            except ProjectionConflict as error:
                LOGGER.warning("RTDB run %s needs reconciliation (%s). Retrying in %ss.", run_id, error, delay)
            except (exceptions.FirebaseError, GoogleAuthError, RequestException, OSError, ValueError):
                LOGGER.warning("RTDB run %s publication failed. Retrying in %ss.", run_id, delay)
            else:
                self.synced[run_id] = int(projection["state_version"])
                self.pending.pop(run_id)
                continue
            self.pending[run_id] = (self.clock() + delay, min(delay * 2, MAX_BACKOFF))
