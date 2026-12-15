"""Verify the independently reviewed migration files for hosted operations."""

import json
import re
from pathlib import Path

from database.migrate import MIGRATIONS, MigrationError, read_migrations


RELEASE = Path(__file__).with_name("migration_release.json")


def load_approved_migrations():
    try:
        release = json.loads(RELEASE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise MigrationError("Could not read the hosted migration release contract.") from None
    if not isinstance(release, list) or not release:
        raise MigrationError("Invalid hosted migration release contract.")
    expected = []
    for version, entry in enumerate(release, start=1):
        if (not isinstance(entry, dict) or set(entry) != {"filename", "sha256"}
                or not isinstance(entry["filename"], str)
                or not re.fullmatch(rf"{version:04d}_[a-z][a-z0-9_]*\.sql", entry["filename"])
                or not isinstance(entry["sha256"], str)
                or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
            raise MigrationError("Invalid hosted migration release contract.")
        expected.append((version, entry["filename"], bytes.fromhex(entry["sha256"])))
    try:
        migrations = tuple(read_migrations(MIGRATIONS))
    except (MigrationError, OSError, UnicodeError):
        raise MigrationError("Hosted migration files do not match the reviewed release.") from None
    if tuple(migration.ledger_entry() for migration in migrations) != tuple(expected):
        raise MigrationError("Hosted migration files do not match the reviewed release.")
    return migrations
