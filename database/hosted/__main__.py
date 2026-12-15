"""Inspect or deploy to the independently reviewed WasteOptima Supabase target."""

import argparse
import getpass
import json
import sys
import warnings
from dataclasses import asdict
from functools import partial
from pathlib import Path

import psycopg

from database.migrate import MigrationError, run_on_verified_connection

from .connection import (
    LOGINS, WRITES, TargetError, authorize, connect_hosted, load_target, read_only_session,
    reject_ambient_settings, require_backend_tls,
)
from .policy import bootstrap_verified_connection, verify_hosted_catalog, verify_runtime
from .release import load_approved_migrations


def _parser():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target", required=True, type=Path, help="Private JSON with reviewed Dashboard values.")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in LOGINS:
        command = commands.add_parser(action, allow_abbrev=False)
        if action in WRITES:
            command.add_argument("--confirm-project", required=True)
            command.add_argument("--approve", choices=[action], required=True, help="Attest explicit authorization.")
        if action == "publish":
            command.add_argument("--gis-root", required=True, type=Path)
            command.add_argument("--manifest", required=True, type=Path)
            command.add_argument("--fingerprint", required=True)
            command.add_argument("--approve-release", required=True, help="Attest separate release authorization.")
    return parser


def _password():
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            password = getpass.getpass("Password for the reviewed PostgreSQL login: ")
        except (getpass.GetPassWarning, EOFError, OSError):
            raise TargetError("An interactive terminal with password echo disabled is required.") from None
    if not password:
        raise TargetError("A password for the selected login is required.")
    return password


def _inspect(connection):
    backend = connection.execute(
        "SELECT ssl FROM pg_catalog.pg_stat_ssl WHERE pid = pg_catalog.pg_backend_pid()"
    ).fetchone()
    info = connection.execute(
        """SELECT current_setting('server_version'), current_database(), session_user,
                  to_regnamespace('wasteoptima') IS NOT NULL,
                  to_regclass('wasteoptima.schema_migration') IS NOT NULL,
                  to_regclass('wasteoptima.gis_dataset_version') IS NOT NULL"""
    ).fetchone()
    roles = connection.execute(
        """SELECT rolname, rolcanlogin FROM pg_catalog.pg_roles
           WHERE rolname IN ('wasteoptima_owner', 'wasteoptima_migrator', 'wasteoptima_app')
           ORDER BY rolname"""
    ).fetchall()
    return dict(zip(("server_version", "database", "login", "schema_present", "ledger_present", "gis_table_present"),
                    info, strict=True)) | {
        "client_verify_full": True, "backend_tls": backend == (True,), "application_roles": roles,
    }


def _execute(args):
    target = load_target(args.target, args.action)
    approval = {
        "confirmation": getattr(args, "confirm_project", None),
        "approved_operation": getattr(args, "approve", None),
        "fingerprint": getattr(args, "fingerprint", None),
        "approved_release": getattr(args, "approve_release", None),
    }
    # Verify authorization and release inputs before the password prompt and any connection.
    authorize(args.action, target, **approval)
    reject_ambient_settings()
    if args.action in {"status", "migrate", "publish"}:
        migrations = load_approved_migrations()
    if args.action == "publish":
        from scripts.gis_manifest import ValidationError, parse_json
        from scripts.validate_gis_dataset import validate_approved

        try:
            release = validate_approved(args.gis_root, parse_json(args.manifest.read_bytes()), args.fingerprint)
        except (ValidationError, OSError):
            raise TargetError("GIS validation failed before connection. Run the read-only GIS validator locally.") from None

    with connect_hosted(target, args.action, _password(), **approval) as connection:
        if args.action == "bootstrap":
            bootstrap_verified_connection(connection)
            return {"schema": "wasteoptima", "roles_staged_nologin": True}
        if args.action in {"inspect", "runtime-check"}:
            with connection.transaction():
                read_only_session(connection)
                if args.action == "inspect":
                    return _inspect(connection)
                require_backend_tls(connection)
                verify_runtime(connection)
                return _inspect(connection) | {"runtime_privileges_verified": True}
        catalog_check = partial(verify_hosted_catalog, connection)
        if args.action in {"status", "migrate"}:
            return asdict(run_on_verified_connection(connection, apply=args.action == "migrate",
                                                     migrations=migrations, verify_catalog=catalog_check))

        from scripts.import_gis_dataset import PublicationError, publish_on_verified_connection

        try:
            return asdict(publish_on_verified_connection(connection, release, migrations=migrations,
                                                         verify_catalog=catalog_check))
        except (PublicationError, ValidationError):
            raise TargetError("Publication or persisted-release verification failed. Inspect before retrying.") from None


def main():
    args = _parser().parse_args()
    try:
        result = _execute(args)
    except (TargetError, MigrationError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except psycopg.Error as error:
        # Primary messages may contain endpoints, credentials, or data.
        code = error.sqlstate or "connection error"
        print(f"PostgreSQL operation failed ({code}). Check status through a fresh verified session before retrying.",
              file=sys.stderr)
        return 1
    except (OSError, ValueError, ImportError):
        print("Could not read the reviewed deployment configuration or load its dependencies.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
