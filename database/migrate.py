"""Explicit transactional PostgreSQL migrations for the authorized local fixture."""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .catalog import capture_catalog, has_application_inheritance
from .test_connection import TestConnectionError, connect_fixture


ROOT = Path(__file__).resolve().parent
MIGRATIONS = ROOT / "migrations"
LOCK_KEY = 731664195051305993
LEDGER_SQL = """
CREATE TABLE wasteoptima.schema_migration (
    version integer PRIMARY KEY CHECK (version > 0),
    filename text NOT NULL UNIQUE CHECK (filename ~ '^[0-9]{4}_[a-z][a-z0-9_]*[.]sql$'),
    checksum bytea NOT NULL CHECK (octet_length(checksum) = 32),
    applied_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(applied_at))
)
"""
FRACTIONS = (
    ("BIODEGRADABLE", "Biodegradabil"),
    ("PAPER_CARDBOARD", "Hârtie și carton"),
    ("PLASTIC_METAL", "Plastic și metal"),
    ("RESIDUAL", "Rezidual"),
)
SQL_TOKEN = re.compile(r"--[^\n]*|'(?:''|[^'])*'|;|[^';\\$\x00-]+|-(?!--)")
ALLOWED_STATEMENT = re.compile(
    r"(?:CREATE TABLE wasteoptima\.[a-z_]\w*\s*\("
    r"|CREATE (?:UNIQUE )?INDEX [a-z_]\w*\s+ON wasteoptima\.[a-z_]\w*\s*\("
    r"|INSERT INTO wasteoptima\.waste_fraction\s*\("
    r"|GRANT (?:SELECT|INSERT) ON (?:wasteoptima\.[a-z_]\w*\s*,\s*)*wasteoptima\.[a-z_]\w*\s+TO wasteoptima_app\s*$"
    r"|GRANT (?:SELECT|INSERT|UPDATE) \([a-z_]\w*(?:\s*,\s*[a-z_]\w*)*\)\s+ON wasteoptima\.[a-z_]\w*\s+TO wasteoptima_app\s*$)",
    re.IGNORECASE,
)


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    filename: str
    checksum: bytes
    source: str

    def ledger_entry(self):
        return self.version, self.filename, self.checksum


@dataclass(frozen=True)
class MigrationStatus:
    applied: int
    pending: int
    applied_now: int = 0


def validate_sql(source):
    """Recognize the narrow syntax of reviewed migrations. Execute the whole file separately."""
    if "/*" in source or "*/" in source or re.search(r"(?i)\bE'", source):
        raise MigrationError("Unsupported migration SQL syntax.")
    cursor = 0
    statement = []
    for token in SQL_TOKEN.finditer(source):
        if token.start() != cursor:
            raise MigrationError("Unsupported migration SQL token.")
        cursor = token.end()
        raw = token.group()
        if raw.startswith("--"):
            statement.append(" ")
        elif raw == ";":
            if not ALLOWED_STATEMENT.match("".join(statement).strip()):
                raise MigrationError("Unsupported migration statement.")
            statement.clear()
        else:
            if not raw.startswith("'") and '"' in raw:
                raise MigrationError("Quoted identifiers are outside the T09 migration grammar.")
            statement.append(raw)
    if cursor != len(source) or "".join(statement).strip():
        raise MigrationError("Migration SQL must use reviewed statements ending with semicolons.")


def read_migrations(directory=MIGRATIONS):
    migrations = []
    for version, path in enumerate(sorted(directory.glob("*.sql")), start=1):
        if not re.fullmatch(rf"{version:04d}_[a-z][a-z0-9_]*\.sql", path.name):
            raise MigrationError("Expected consecutive, uniquely numbered migration files.")
        raw = path.read_bytes()
        if not raw or b"\r" in raw or raw.startswith(b"\xef\xbb\xbf"):
            raise MigrationError("Migration files must be UTF-8 without BOM and use LF.")
        source = raw.decode("utf-8")
        validate_sql(source)
        migrations.append(Migration(version, path.name, hashlib.sha256(raw).digest(), source))
    if not migrations:
        raise MigrationError("No versioned migration files were found.")
    return migrations


def enter_migration_transaction(connection, *, read_only, shared_lock=False):
    connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED " + ("READ ONLY" if read_only else "READ WRITE"))
    connection.execute("SET LOCAL search_path = pg_catalog, pg_temp")
    connection.execute("SET LOCAL standard_conforming_strings = on")
    connection.execute("SET LOCAL lock_timeout = '15s'")
    connection.execute("SET LOCAL statement_timeout = '30s'")
    if connection.execute("SELECT session_user, current_user").fetchone() != (
        "wasteoptima_migrator", "wasteoptima_migrator"
    ):
        raise MigrationError("Expected the dedicated migration login.")
    connection.execute("SET LOCAL ROLE wasteoptima_owner")
    if connection.execute("SELECT current_user").fetchone() != ("wasteoptima_owner",):
        raise MigrationError("Could not assume the application owner role.")
    if shared_lock:
        connection.execute("SELECT pg_advisory_xact_lock_shared(%s::bigint)", (LOCK_KEY,))
    else:
        connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (LOCK_KEY,))


def _verify_catalog(actual, expected):
    if actual != expected:
        differences = [
            name
            for section in ("groups", "objects")
            for name in sorted(actual[section].keys() | expected[section].keys())
            if actual[section].get(name) != expected[section].get(name)
        ]
        raise MigrationError("Application schema drift: " + ", ".join(differences))


def _capture_application_catalog(connection):
    if has_application_inheritance(connection):
        raise MigrationError(
            "Application schema drift: inheritance or partitioning involves wasteoptima. "
            "Inspect parent and child schemas in pg_catalog.pg_inherits before retrying."
        )
    return capture_catalog(connection)


def _verified_prefix(connection, migrations, expected, verify_catalog):
    actual = _capture_application_catalog(connection)
    ledger_signature = actual["objects"].get("schema_migration")
    if ledger_signature is None:
        verify_catalog(actual, expected["0"])
        return 0
    if ledger_signature != expected["1"]["objects"]["schema_migration"]:
        raise MigrationError("Migration ledger structure differs from the reviewed contract.")
    history = connection.execute(
        "SELECT version, filename, checksum FROM wasteoptima.schema_migration ORDER BY version"
    ).fetchall()
    if not history:
        raise MigrationError("The initialized migration ledger must have applied history.")
    if len(history) > len(migrations):
        raise MigrationError("Database is ahead of local migration history or historical files are missing.")
    if history != [migration.ledger_entry() for migration in migrations[:len(history)]]:
        raise MigrationError("Applied migration version, filename or checksum differs from local history.")
    if str(len(history)) not in expected:
        raise MigrationError("Missing reviewed schema contract for applied version.")
    verify_catalog(actual, expected[str(len(history))])
    if len(history) >= 2:
        verify_fractions(connection)
    return len(history)


def _read_catalog_contract():
    return json.loads((ROOT / "catalog_pg17.json").read_text(encoding="utf-8"))


def require_current_schema(connection, *, migrations=None, verify_catalog=_verify_catalog):
    """Verify on a connection holding the transaction-level migration lock."""
    if migrations is None:
        migrations = read_migrations()
    if _verified_prefix(connection, migrations, _read_catalog_contract(), verify_catalog) != len(migrations):
        raise MigrationError("Pending migrations. Apply them before import.")


def run_on_verified_connection(connection, *, apply, migration_dir=MIGRATIONS, migrations=None,
                               verify_catalog=_verify_catalog):
    """Run on a connection authenticated and authorized by the calling entry point."""
    if migrations is None:
        migrations = read_migrations(migration_dir)
    expected = _read_catalog_contract()
    with connection.transaction():
        enter_migration_transaction(connection, read_only=not apply)
        applied = _verified_prefix(connection, migrations, expected, verify_catalog)
        pending = migrations[applied:]
        if not apply or not pending:
            return MigrationStatus(applied, len(pending))
        if not applied:
            connection.execute(LEDGER_SQL)
        for migration in pending:
            connection.execute(migration.source, prepare=False)
            connection.execute(
                "INSERT INTO wasteoptima.schema_migration (version, filename, checksum) VALUES (%s, %s, %s)",
                migration.ledger_entry(),
            )
            version = str(migration.version)
            if version not in expected:
                raise MigrationError("Missing reviewed schema contract for migration version.")
            verify_catalog(_capture_application_catalog(connection), expected[version])
            if migration.version >= 2:
                verify_fractions(connection)
        return MigrationStatus(len(migrations), 0, len(pending))


def verify_fractions(connection):
    rows = connection.execute(
        'SELECT fraction_code, display_name FROM wasteoptima.waste_fraction ORDER BY fraction_code COLLATE "C"'
    ).fetchall()
    if rows != list(FRACTIONS):
        raise MigrationError("Waste fraction reference records differ from the approved codes and names.")


def run_migrations(*, migration_dir=MIGRATIONS):
    with connect_fixture() as connection:
        return run_on_verified_connection(connection, migration_dir=migration_dir, apply=True)


def read_status(*, migration_dir=MIGRATIONS):
    with connect_fixture() as connection:
        return run_on_verified_connection(connection, migration_dir=migration_dir, apply=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("migrate", "status"))
    args = parser.parse_args()
    try:
        result = run_migrations() if args.action == "migrate" else read_status()
    except (MigrationError, TestConnectionError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"PostgreSQL operation failed ({error.sqlstate or 'connection error'}).", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError):
        print("Could not read the local migration files or reviewed schema contract.", file=sys.stderr)
        return 1
    print(f"Applied: {result.applied}; pending: {result.pending}; applied now: {result.applied_now}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
