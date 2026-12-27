"""Hosted policy rehearsal using the disposable identity and real PostgreSQL TLS."""

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from psycopg import sql

from database.hosted import connection as hosted
from database.hosted import policy, release as migration_release
from database.hosted.__main__ import _execute, _parser
from database.migrate import LOCK_KEY, MIGRATIONS, MigrationError, read_migrations, run_on_verified_connection
from database.test_connection import TestConnectionError, connect_fixture
from scripts import import_gis_dataset as importer
from scripts.tests.gis_fixture import approved, dataset
from scripts.validate_gis_dataset import validate_approved


ADMIN = "rehearsal_admin"
PROJECT = "a" * 20


@pytest.fixture
def ca(tmp_path):
    path = tmp_path / "ca.crt"
    path.write_bytes(base64.b64decode(os.environ["WASTEOPTIMA_TEST_CA_BASE64"], validate=True))
    return path


@pytest.fixture
def target_file(tmp_path, ca):
    config = {
        "project_ref": PROJECT, "host": "aws-0-eu-central-1.pooler.supabase.com",
        "port": 5432, "database": "postgres", "login": "postgres",
        "ca_file": str(ca), "ca_sha256": hosted.REVIEWED_CA_SHA256,
    }
    path = tmp_path / "target.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path, config


@pytest.fixture
def release_files(tmp_path, monkeypatch):
    directory = tmp_path / "migrations"
    directory.mkdir()
    for source in MIGRATIONS.glob("*.sql"):
        shutil.copyfile(source, directory / source.name)
    contract = tmp_path / "release.json"
    shutil.copyfile(migration_release.RELEASE, contract)
    monkeypatch.setattr(migration_release, "MIGRATIONS", directory)
    monkeypatch.setattr(migration_release, "RELEASE", contract)
    return sorted(directory.glob("*.sql")), contract


def _migration_command(target_file, action, *, manifest=None, fingerprint=None):
    path, config = target_file
    path.write_text(json.dumps(config | {"login": "wasteoptima_migrator"}), encoding="utf-8")
    args = ["--target", str(path), action]
    if action in hosted.WRITES:
        args += ["--confirm-project", PROJECT, "--approve", action]
    if action == "publish":
        args += ["--gis-root", str(manifest.parent), "--manifest", str(manifest),
                 "--fingerprint", fingerprint, "--approve-release", fingerprint]
    return _parser().parse_args(args)


@pytest.mark.parametrize("action", ["status", "migrate", "publish"])
def test_hosted_rejects_comment_only_change_before_connection(release_files, target_file, action):
    files, _ = release_files
    original = migration_release.load_approved_migrations()
    files[0].write_bytes(files[0].read_bytes() + b"\n-- Harmless comment.\n")
    assert read_migrations(files[0].parent)[0].checksum != original[0].checksum
    args = _migration_command(target_file, action, manifest=files[0].parent / "unused.json", fingerprint="1" * 64)
    with patch("database.hosted.__main__._password") as password, \
            patch("database.hosted.__main__.connect_hosted") as connect:
        with pytest.raises(MigrationError, match="do not match the reviewed release"):
            _execute(args)
    password.assert_not_called()
    connect.assert_not_called()


@pytest.mark.parametrize("change", ["missing", "extra", "rename", "order", "malformed hash", "incorrect hash"])
def test_hosted_rejects_unreviewed_migration_inventory(release_files, change):
    files, contract = release_files
    entries = json.loads(contract.read_text(encoding="utf-8"))
    if change == "missing":
        files[-1].unlink()
    elif change == "extra":
        shutil.copyfile(files[-1], files[-1].with_name("0007_extra.sql"))
    elif change == "rename":
        files[0].rename(files[0].with_name("0001_renamed.sql"))
    elif change == "order":
        entries.reverse()
    elif change == "malformed hash":
        entries[0]["sha256"] = "invalid"
    else:
        entries[0]["sha256"] = "0" * 64
    contract.write_text(json.dumps(entries), encoding="utf-8")
    with pytest.raises(MigrationError, match="hosted migration release|do not match the reviewed release"):
        migration_release.load_approved_migrations()


@pytest.mark.parametrize(("field", "value"), [
    ("project_ref", "unexpected"),
    ("host", "127.0.0.1"),
    ("host", "aws-0-eu-central-1.pooler.supabase.com,localhost"),
    ("host", "aws-0-eu-central-1.pooler.supabase.com.invalid"),
    ("port", 6543),
    ("database", "other"),
    ("login", "wasteoptima_app"),
    ("hostaddr", "127.0.0.1"),
    ("service", "override"),
    ("options", "-c role=postgres"),
    ("sslmode", "require"),
    ("ca_sha256", "0" * 64),
    ("dsn", "postgresql://localhost/override"),
])
def test_unapproved_connection_parameters(target_file, field, value):
    path, config = target_file
    path.write_text(json.dumps(config | {field: value}), encoding="utf-8")
    with pytest.raises(hosted.TargetError):
        hosted.load_target(path, "bootstrap")


def test_missing_config_cannot_fall_back_to_database_url(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/synthetic")
    with pytest.raises(hosted.TargetError, match="Missing or invalid"):
        hosted.load_target(tmp_path / "missing.json", "inspect")


@pytest.mark.parametrize("variable", ["PGSERVICE", "PGHOSTADDR", "PGOPTIONS", "PGSSLROOTCERT", "PGSSLMODE", "OPENSSL_CONF"])
def test_ambient_redirect_is_rejected(monkeypatch, variable):
    monkeypatch.setenv(variable, "synthetic")
    with pytest.raises(hosted.TargetError, match="ambient"):
        hosted.reject_ambient_settings()


def test_ca_fingerprint_and_certificate_profile(target_file, tmp_path):
    path, config = target_file
    target = hosted.load_target(path, "inspect")
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(target.ca_file.read_text().strip())).hexdigest()
    assert hosted.certificate_bytes(target.ca_file, fingerprint) == target.ca_file.read_bytes()
    with pytest.raises(hosted.TargetError, match="fingerprint"):
        hosted.certificate_bytes(target.ca_file, "0" * 64)
    with pytest.raises(hosted.TargetError, match="read"):
        hosted.certificate_bytes(tmp_path / "missing.crt", target.ca_sha256)
    path.write_text(json.dumps({key: value for key, value in config.items() if key != "ca_sha256"}))
    with pytest.raises(hosted.TargetError, match="fields"):
        hosted.load_target(path, "inspect")


@pytest.mark.parametrize(("operation", "approved_operation", "confirmation", "fingerprint", "release"), [
    ("bootstrap", None, PROJECT, None, None),
    ("bootstrap", "bootstrap", "b" * 20, None, None),
    ("migrate", "bootstrap", PROJECT, None, None),
    ("publish", "publish", PROJECT, "1" * 64, None),
    ("publish", "publish", PROJECT, "1" * 64, "2" * 64),
])
def test_missing_or_mismatched_write_authorization(target_file, operation, approved_operation, confirmation,
                                                    fingerprint, release):
    path, config = target_file
    assert path.is_file()
    target = hosted.HostedTarget(**(config | {"ca_file": Path(config["ca_file"]), "login": hosted.LOGINS[operation]}))
    with pytest.raises(hosted.TargetError, match="approval"):
        with hosted.connect_hosted(target, operation, "synthetic only", confirmation=confirmation,
                                   approved_operation=approved_operation, fingerprint=fingerprint,
                                   approved_release=release):
            pytest.fail("Unauthorized operation opened a connection.")


def test_wrong_release_is_refused_before_password_prompt(target_file):
    path, config = target_file
    path.write_text(json.dumps(config | {"login": "wasteoptima_migrator"}))
    args = _parser().parse_args(["--target", str(path), "publish", "--confirm-project", PROJECT,
        "--approve", "publish", "--gis-root", "/no-source", "--manifest", "/no-manifest",
        "--fingerprint", "1" * 64, "--approve-release", "2" * 64])
    with patch("database.hosted.__main__._password", side_effect=AssertionError("unexpected password prompt")):
        with pytest.raises(hosted.TargetError, match="Separate publication approval"):
            _execute(args)


def test_fixture_refuses_production_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/synthetic")
    with pytest.raises(TestConnectionError, match="Ambient"):
        with connect_fixture("postgres"):
            pytest.fail("Fixture accepted a production variable.")


def test_real_tls_and_encrypted_backend_gate(ca):
    with connect_fixture(ADMIN, tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        hosted.verify_client_tls(
            connection, host=os.environ["WASTEOPTIMA_TEST_HOST"], port=5432,
            dbname=os.environ["WASTEOPTIMA_TEST_DATABASE"], user=ADMIN, ca_path=ca,
            resolved_address=os.environ["WASTEOPTIMA_TEST_HOST"],
        )
        with pytest.raises(hosted.TargetError, match="client TLS"):
            hosted.verify_client_tls(connection, host=os.environ["WASTEOPTIMA_TEST_HOST"], port=5432,
                                     dbname=os.environ["WASTEOPTIMA_TEST_DATABASE"], user=ADMIN, ca_path=ca,
                                     resolved_address="127.0.0.1")
        hosted.require_backend_tls(connection)
    with connect_fixture(ADMIN) as connection, connection.transaction():
        hosted.read_only_session(connection)
        with pytest.raises(hosted.TargetError, match="backend TLS"):
            hosted.require_backend_tls(connection)
        with pytest.raises(hosted.TargetError, match="client TLS"):
            hosted.verify_client_tls(connection, host=os.environ["WASTEOPTIMA_TEST_HOST"], port=5432,
                                     dbname=os.environ["WASTEOPTIMA_TEST_DATABASE"], user=ADMIN, ca_path=ca,
                                     resolved_address=os.environ["WASTEOPTIMA_TEST_HOST"])


@pytest.fixture
def empty(ca):
    with connect_fixture("postgres", tls_root=ca) as connection, connection.transaction():
        # This reset is scoped to the guard-verified disposable database.
        connection.execute("DROP SCHEMA IF EXISTS wasteoptima CASCADE")
        for role in policy.ROLES:
            if connection.execute("SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = %s)", (role,)).fetchone()[0]:
                connection.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                connection.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


@pytest.fixture
def bootstrapped(empty, ca):
    with connect_fixture(ADMIN, tls_root=ca) as connection:
        policy.bootstrap_verified_connection(connection, admin=ADMIN)


@pytest.fixture
def provisioned(bootstrapped, ca):
    with connect_fixture(ADMIN, tls_root=ca) as connection, connection.transaction():
        for login, secret in (("wasteoptima_migrator", "MIGRATOR"), ("wasteoptima_app", "APP")):
            connection.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(login), sql.Literal(os.environ[f"WASTEOPTIMA_TEST_{secret}_PASSWORD"])
            ))
    with connect_fixture("postgres", tls_root=ca) as connection, connection.transaction():
        # Nonce access is needed only in rehearsal, independent of application privileges.
        connection.execute("GRANT USAGE ON SCHEMA wasteoptima_fixture TO wasteoptima_migrator, wasteoptima_app")
        connection.execute("GRANT SELECT ON wasteoptima_fixture.identity TO wasteoptima_migrator, wasteoptima_app")


@contextmanager
def migrator(ca):
    with connect_fixture(tls_root=ca) as connection:
        yield connection, partial(policy.verify_hosted_catalog, connection, admin=ADMIN)


@pytest.fixture
def installed(provisioned, ca):
    with migrator(ca) as (connection, check):
        assert run_on_verified_connection(connection, apply=True, verify_catalog=check).applied_now == 7


def _managed_acl(connection):
    return connection.execute(
        """SELECT (SELECT datacl::text FROM pg_database WHERE datname=current_database()),
                  (SELECT nspacl::text FROM pg_namespace WHERE nspname='public'),
                  (SELECT c.relacl::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                   WHERE n.nspname='managed_rehearsal' AND c.relname='example'),
                  (SELECT defaclacl::text FROM pg_default_acl
                   WHERE defaclnamespace='public'::regnamespace AND defaclobjtype='r')"""
    ).fetchone()


def test_exact_bootstrap_as_non_superuser_preserves_managed_acl(empty, ca):
    with connect_fixture(ADMIN, tls_root=ca) as connection:
        assert connection.execute("SELECT rolsuper, rolcreaterole FROM pg_roles WHERE rolname=current_user").fetchone() == (False, True)
        before = _managed_acl(connection)
        policy.bootstrap_verified_connection(connection, admin=ADMIN)
        assert _managed_acl(connection) == before
        policy.verify_security(connection, admin=ADMIN, staged=True)
        assert connection.execute("SELECT pg_has_role(current_user, 'wasteoptima_owner', 'SET')").fetchone() == (False,)
        assert connection.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='wasteoptima'").fetchone() == ("wasteoptima_owner",)
        with pytest.raises(MigrationError, match="already exist"):
            policy.bootstrap_verified_connection(connection, admin=ADMIN)


def test_bootstrap_rolls_back_after_ddl(empty, ca, tmp_path, monkeypatch):
    original = (policy.DIRECTORY / "bootstrap.sql").read_bytes()
    (tmp_path / "bootstrap.sql").write_bytes(original + b"\nSELECT 1/0;\n")
    monkeypatch.setattr(policy, "DIRECTORY", tmp_path)
    with connect_fixture(ADMIN, tls_root=ca) as connection:
        with pytest.raises(psycopg.errors.DivisionByZero):
            policy.bootstrap_verified_connection(connection, admin=ADMIN)
        assert connection.execute("SELECT to_regnamespace('wasteoptima')").fetchone() == (None,)
        assert connection.execute("SELECT count(*) FROM pg_roles WHERE rolname = ANY(%s)",
                                  (policy.ROLES,)).fetchone() == (0,)


def test_bootstrap_refuses_unexpected_preexisting_schema(empty, ca):
    with connect_fixture(ADMIN, tls_root=ca) as connection:
        connection.execute("CREATE SCHEMA wasteoptima")
        with pytest.raises(MigrationError, match="already exist"):
            policy.bootstrap_verified_connection(connection, admin=ADMIN)


def test_bootstrap_refuses_plaintext_backend(empty):
    with connect_fixture(ADMIN) as connection:
        with pytest.raises(hosted.TargetError, match="backend TLS"):
            policy.bootstrap_verified_connection(connection, admin=ADMIN)
        assert connection.execute("SELECT to_regnamespace('wasteoptima')").fetchone() == (None,)


def test_migration_status_and_rerun_with_no_gis(provisioned, ca):
    with migrator(ca) as (connection, check):
        def read_only_check(actual, expected):
            assert connection.execute("SHOW transaction_read_only").fetchone() == ("on",)
            check(actual, expected)

        assert run_on_verified_connection(connection, apply=False, verify_catalog=read_only_check).pending == 7
        assert run_on_verified_connection(connection, apply=True, verify_catalog=check).applied_now == 7
        assert run_on_verified_connection(connection, apply=False, verify_catalog=read_only_check).applied == 7
        assert run_on_verified_connection(connection, apply=True, verify_catalog=check).applied_now == 0
    assert counts(ca) == (0,) * 10


@pytest.mark.parametrize("prefix", [3, 4, 5, 6])
def test_hosted_upgrade_from_previous_release(provisioned, ca, prefix):
    migrations = migration_release.load_approved_migrations()
    with migrator(ca) as (connection, check):
        assert run_on_verified_connection(connection, apply=True, migrations=migrations[:prefix],
                                          verify_catalog=check).applied_now == prefix
        status = run_on_verified_connection(connection, apply=False, migrations=migrations, verify_catalog=check)
        assert (status.applied, status.pending) == (prefix, 7 - prefix)
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection:
        assert connection.execute("SELECT to_regclass('wasteoptima.telemetry') IS NOT NULL").fetchone() == (prefix >= 5,)
    with migrator(ca) as (connection, check):
        status = run_on_verified_connection(connection, apply=True, migrations=migrations, verify_catalog=check)
        assert (status.applied, status.pending, status.applied_now) == (7, 0, 7 - prefix)
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        policy.verify_runtime(connection, admin=ADMIN)
        assert connection.execute("SELECT count(*) FROM wasteoptima.simulation_run").fetchone() == (0,)


@pytest.mark.parametrize("action", ["migrate", "status", "publish"])
def test_hosted_uses_prechecked_migrations(provisioned, ca, release_files, target_file, dataset, approved,
                                          monkeypatch, action):
    from database.hosted import __main__ as cli

    files, _ = release_files
    original = migration_release.load_approved_migrations()
    if action != "migrate":
        with migrator(ca) as (connection, check):
            run_on_verified_connection(connection, apply=True, migrations=original, verify_catalog=check)
    manifest = dataset / "manifest.json"
    manifest.write_text(json.dumps(approved), encoding="utf-8")

    @contextmanager
    def connect_after_edit(*args, **kwargs):
        files[0].write_bytes(files[0].read_bytes() +
                             b"\nCREATE TABLE wasteoptima.schema_migration (id integer);\n")
        with connect_fixture(tls_root=ca) as connection:
            yield connection

    monkeypatch.setattr(cli, "_password", lambda: "synthetic")
    monkeypatch.setattr(cli, "connect_hosted", connect_after_edit)
    monkeypatch.setattr(cli, "verify_hosted_catalog", partial(policy.verify_hosted_catalog, admin=ADMIN))
    result = _execute(_migration_command(target_file, action, manifest=manifest, fingerprint=approved["fingerprint"]))
    if action == "publish":
        assert result["created"]
    else:
        assert (result["applied"], result["pending"], result["applied_now"]) == (7, 0, 7 if action == "migrate" else 0)
    with connect_fixture("postgres", tls_root=ca) as connection:
        assert connection.execute(
            "SELECT version, filename, checksum FROM wasteoptima.schema_migration ORDER BY version"
        ).fetchall() == [migration.ledger_entry() for migration in original]


def test_runtime_and_api_privileges(installed, ca):
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        policy.verify_runtime(connection, admin=ADMIN)
        assert connection.execute("SHOW transaction_read_only").fetchone() == ("on",)
        assert connection.execute("SELECT session_user, current_user").fetchone() == ("wasteoptima_app",) * 2
        for statement in (
            "SET ROLE wasteoptima_owner", "SET ROLE wasteoptima_migrator",
            "SELECT count(*) FROM wasteoptima.schema_migration",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
                connection.execute(statement)
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("UPDATE wasteoptima.collection_platform SET name='fixture'")
    with connect_fixture("postgres", tls_root=ca) as connection, connection.transaction():
        for role in policy.API_ROLES:
            with connection.transaction(force_rollback=True):
                connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
                    connection.execute("SELECT count(*) FROM wasteoptima.collection_platform")


def test_runtime_cli_requires_encrypted_backend(installed, ca, target_file, monkeypatch):
    path, config = target_file
    path.write_text(json.dumps(config | {"login": "wasteoptima_app"}))
    args = _parser().parse_args(["--target", str(path), "runtime-check"])
    # Bind only the command dispatch to a real TLS or plaintext disposable connection.
    # The fixture has a different administrative role from the hosted target contract.
    from database.hosted import __main__ as cli

    check = partial(policy.verify_runtime, admin=ADMIN)
    monkeypatch.setattr(cli, "_password", lambda: "synthetic")
    monkeypatch.setattr(cli, "verify_runtime", check)
    monkeypatch.setattr(cli, "connect_hosted", lambda *args, **kwargs: connect_fixture("wasteoptima_app", tls_root=ca))
    assert _execute(args)["runtime_privileges_verified"]
    monkeypatch.setattr(cli, "connect_hosted", lambda *args, **kwargs: connect_fixture("wasteoptima_app"))
    with pytest.raises(hosted.TargetError, match="backend TLS"):
        _execute(args)


@pytest.mark.parametrize(("ddl", "error"), [
    ("CREATE TABLE wasteoptima_fixture.shadow () INHERITS (wasteoptima.population_cell)", "inheritance"),
    ("CREATE TABLE wasteoptima.shadow () INHERITS (wasteoptima_fixture.identity)", "inheritance"),
    ("CREATE VIEW wasteoptima.shadow AS SELECT 1 AS id", "schema drift"),
    ("CREATE FUNCTION wasteoptima.shadow() RETURNS integer LANGUAGE sql AS 'SELECT 1'", "schema drift"),
    ("CREATE SEQUENCE wasteoptima.shadow", "schema drift"),
    ("ALTER SCHEMA wasteoptima OWNER TO postgres; GRANT CREATE ON SCHEMA wasteoptima TO wasteoptima_owner",
     "schema drift"),
    ("GRANT USAGE ON SCHEMA wasteoptima TO rehearsal_admin", "schema drift"),
    ("ALTER ROLE wasteoptima_app SET search_path = public, pg_catalog", "persistent role search_path"),
    ("ALTER ROLE wasteoptima_migrator RESET search_path", "persistent role search_path"),
    ("ALTER ROLE wasteoptima_app IN DATABASE {} SET search_path = public, pg_catalog",
     "database-specific role search_path"),
    ("ALTER ROLE wasteoptima_migrator IN DATABASE {} SET search_path = public, pg_catalog",
     "database-specific role search_path"),
    ("GRANT SELECT ON wasteoptima.schema_migration TO wasteoptima_app", "schema drift"),
    ("GRANT UPDATE (name) ON wasteoptima.collection_platform TO wasteoptima_app", "schema drift"),
])
def test_runtime_rejects_catalog_and_policy_drift(installed, ca, ddl, error):
    with connect_fixture("postgres", tls_root=ca) as connection:
        connection.execute(sql.SQL(ddl).format(sql.Identifier(connection.info.dbname)) if "{}" in ddl else ddl)
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        with pytest.raises(MigrationError, match=error):
            policy.verify_runtime(connection, admin=ADMIN)


def test_fresh_migrator_status_detects_ledger_drift_outside_runtime_checks(installed, ca):
    with connect_fixture("postgres", tls_root=ca) as connection:
        connection.execute("UPDATE wasteoptima.schema_migration SET checksum = %s WHERE version = 1", (bytes(32),))
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        policy.verify_runtime(connection, admin=ADMIN)
    with migrator(ca) as (connection, check):
        with pytest.raises(MigrationError, match="Applied migration version, filename or checksum"):
            run_on_verified_connection(connection, apply=False, migrations=migration_release.load_approved_migrations(),
                                       verify_catalog=check)


@pytest.mark.parametrize(("ddl", "error"), [
    ("ALTER TABLE wasteoptima.container DROP CONSTRAINT container_cursor_pair", "schema drift"),
    ("GRANT SELECT (name) ON wasteoptima.collection_platform TO anon", "schema drift"),
    ("GRANT wasteoptima_owner TO wasteoptima_app", "membership"),
    ("GRANT USAGE ON SCHEMA wasteoptima TO service_role", "API role"),
    ("GRANT CREATE ON SCHEMA public TO wasteoptima_app", "privileges"),
    ("GRANT USAGE ON SCHEMA auth TO wasteoptima_app; GRANT SELECT (id) ON auth.synthetic_private TO wasteoptima_app",
     "unrelated protected objects"),
    ("CREATE TABLE wasteoptima_fixture.shadow () INHERITS (wasteoptima.population_cell)", "inheritance"),
    ("ALTER PUBLICATION supabase_realtime ADD TABLE wasteoptima.collection_platform", "publication"),
    ("ALTER DEFAULT PRIVILEGES FOR ROLE wasteoptima_owner GRANT EXECUTE ON FUNCTIONS TO PUBLIC", "schema drift"),
])
def test_hosted_catalog_rejects_drift(installed, ca, ddl, error):
    with connect_fixture("postgres", tls_root=ca) as connection:
        connection.execute(ddl)
    with migrator(ca) as (connection, check):
        with pytest.raises(MigrationError, match=error):
            run_on_verified_connection(connection, apply=False, verify_catalog=check)
    # Persistent drift outside the application schema must be undone for following cases.
    if ddl.startswith("GRANT CREATE ON SCHEMA public"):
        with connect_fixture("postgres", tls_root=ca) as connection:
            connection.execute("REVOKE CREATE ON SCHEMA public FROM wasteoptima_app")


def test_hosted_migration_failure_rolls_back(provisioned, ca, tmp_path):
    for source in sorted(MIGRATIONS.glob("*.sql")):
        data = source.read_bytes()
        if source.name.startswith("0002"):
            data += b"\nCREATE TABLE wasteoptima.schema_migration (id integer);\n"
        (tmp_path / source.name).write_bytes(data)
    with migrator(ca) as (connection, check):
        with pytest.raises(psycopg.errors.DuplicateTable):
            run_on_verified_connection(connection, apply=True, migration_dir=tmp_path, verify_catalog=check)
    with migrator(ca) as (connection, check):
        assert run_on_verified_connection(connection, apply=False, verify_catalog=check).applied == 0


def test_uncertain_acknowledgement_uses_fresh_status(provisioned, ca):
    class LostAcknowledgement:
        def __init__(self, connection):
            self.connection = connection

        def __getattr__(self, name):
            return getattr(self.connection, name)

        @contextmanager
        def transaction(self):
            with self.connection.transaction():
                yield
            raise psycopg.OperationalError("synthetic acknowledgement loss after commit")

    with migrator(ca) as (connection, check):
        with pytest.raises(psycopg.OperationalError, match="synthetic"):
            run_on_verified_connection(LostAcknowledgement(connection), apply=True, verify_catalog=check)
    with migrator(ca) as (connection, check):
        assert run_on_verified_connection(connection, apply=False, verify_catalog=check).applied == 7
        assert run_on_verified_connection(connection, apply=True, verify_catalog=check).applied_now == 0


def test_concurrent_hosted_migrations_recheck_under_lock(provisioned, ca):
    def migrate():
        with migrator(ca) as (connection, check):
            return run_on_verified_connection(connection, apply=True, verify_catalog=check).applied_now

    with ThreadPoolExecutor(max_workers=2) as pool, connect_fixture("postgres", tls_root=ca) as blocker:
        with blocker.transaction():
            blocker.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (LOCK_KEY,))
            jobs = [pool.submit(migrate) for _ in range(2)]
            for _ in range(100):
                waiting = blocker.execute("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted").fetchone()[0]
                if waiting == 2:
                    break
                time.sleep(0.03)
            assert waiting == 2
        assert sorted(job.result(timeout=15) for job in jobs) == [0, 7]


def counts(ca):
    with connect_fixture("postgres", tls_root=ca) as connection:
        return connection.execute(
            """SELECT (SELECT count(*) FROM wasteoptima.gis_dataset_version),
                      (SELECT count(*) FROM wasteoptima.gis_artifact),
                      (SELECT count(*) FROM wasteoptima.collection_platform),
                      (SELECT count(*) FROM wasteoptima.population_cell),
                      (SELECT count(*) FROM wasteoptima.simulation_scenario),
                      (SELECT count(*) FROM wasteoptima.simulation_run),
                      (SELECT count(*) FROM wasteoptima.run_platform),
                      (SELECT count(*) FROM wasteoptima.population_assignment),
                      (SELECT count(*) FROM wasteoptima.container),
                      (SELECT count(*) FROM wasteoptima.vehicle)"""
        ).fetchone()


def publish(ca, release):
    with migrator(ca) as (connection, check):
        return importer.publish_on_verified_connection(connection, release, verify_catalog=check)


def test_hosted_policy_synthetic_publication_and_reimport(installed, ca, dataset, approved):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    first, second = publish(ca, release), publish(ca, release)
    assert first.created and not second.created and first.dataset_id == second.dataset_id
    assert (first.artifact_count, first.platform_count, first.cell_count, first.population) == (9, 2, 2, "5.000000000000")
    assert counts(ca) == (1, 9, 2, 2, 0, 0, 0, 0, 0, 0)
    with connect_fixture("postgres", tls_root=ca) as connection:
        connection.execute("UPDATE wasteoptima.population_cell SET baseline_distance_m = baseline_distance_m + 1")
    with pytest.raises(importer.PublicationError, match="population cell content"):
        publish(ca, release)


def test_hosted_policy_publication_rollback(installed, ca, dataset, approved, monkeypatch):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    original = importer._insert_batch

    def duplicate_cell(connection, release_id, table, columns, rows):
        if table == "population_cell":
            rows = (*rows, rows[0])
        return original(connection, release_id, table, columns, rows)

    monkeypatch.setattr(importer, "_insert_batch", duplicate_cell)
    with pytest.raises(psycopg.errors.UniqueViolation):
        publish(ca, release)
    assert counts(ca) == (0,) * 10


def _client_command(ca, password_file, command):
    # Derive the target from an already TLS- and nonce-verified disposable connection.
    with connect_fixture(tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        hosted.require_backend_tls(connection)
        info = connection.info
        password_file.write_text(
            f"{info.host}:{info.port}:{info.dbname}:{info.user}:{os.environ['WASTEOPTIMA_TEST_MIGRATOR_PASSWORD']}\n",
            encoding="ascii",
        )
        password_file.chmod(0o600)
        env = os.environ | {
            "PGHOST": info.host, "PGHOSTADDR": info.hostaddr, "PGPORT": str(info.port), "PGDATABASE": info.dbname,
            "PGUSER": info.user, "PGPASSFILE": str(password_file), "PGSSLMODE": "verify-full",
            "PGSSLROOTCERT": str(ca), "PGGSSENCMODE": "disable", "PGCONNECT_TIMEOUT": "5",
        }
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
    finally:
        password_file.unlink(missing_ok=True)
    if result.returncode:
        pytest.fail(f"{command[0]} failed on the verified disposable database (exit {result.returncode}).")
    return result.stdout


def test_synthetic_schema_backup_restores_to_separate_verified_database(installed, ca, dataset, approved,
                                                               tmp_path, monkeypatch):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    first = publish(ca, release)
    assert first.created
    archive = tmp_path / "synthetic.dump"
    password_file = tmp_path / "fixture.pgpass"
    _client_command(ca, password_file, [
        "pg_dump", "--role=wasteoptima_owner", "--format=custom", "--schema=wasteoptima",
        "--lock-wait-timeout=5s", "--file", str(archive),
    ])
    inventory = subprocess.check_output(["pg_restore", "--list", str(archive)], text=True, timeout=10)
    schema_line = re.compile(r"^\d+; \d+ \d+ SCHEMA - wasteoptima wasteoptima_owner$")
    restore_list = tmp_path / "restore.list"
    entries = inventory.splitlines()
    assert sum(bool(schema_line.fullmatch(line)) for line in entries) == 1
    restore_list.write_text("\n".join(line for line in entries if not schema_line.fullmatch(line)) + "\n")

    restore_database = os.environ["WASTEOPTIMA_RESTORE_DATABASE"]
    assert restore_database != os.environ["WASTEOPTIMA_TEST_DATABASE"]
    monkeypatch.setenv("WASTEOPTIMA_TEST_DATABASE", restore_database)
    monkeypatch.setenv("WASTEOPTIMA_TEST_NONCE", os.environ["WASTEOPTIMA_RESTORE_NONCE"])
    # Roles are cluster-wide. Prepare only the empty schema and local defaults on the verified restore database.
    with connect_fixture("postgres", tls_root=ca) as connection, connection.transaction():
        assert connection.execute("SELECT to_regnamespace('wasteoptima')").fetchone() == (None,)
        connection.execute("CREATE SCHEMA wasteoptima AUTHORIZATION wasteoptima_owner")
        connection.execute("GRANT USAGE ON SCHEMA wasteoptima TO wasteoptima_app")
        connection.execute("ALTER DEFAULT PRIVILEGES FOR ROLE wasteoptima_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC")
        connection.execute("GRANT USAGE ON SCHEMA wasteoptima_fixture TO wasteoptima_migrator, wasteoptima_app")
        connection.execute("GRANT SELECT ON wasteoptima_fixture.identity TO wasteoptima_migrator, wasteoptima_app")
    _client_command(ca, password_file, [
        "pg_restore", "--dbname", restore_database, "--role=wasteoptima_owner", "--no-owner", "--no-acl", "--single-transaction",
        "--exit-on-error", "--use-list", str(restore_list), str(archive),
    ])
    with connect_fixture(tls_root=ca) as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        for privilege, key in (("SELECT", "runtime_reads"), ("INSERT", "runtime_inserts")):
            tables = sql.SQL(", ").join(sql.Identifier("wasteoptima", name) for name in policy.SECURITY[key])
            connection.execute(sql.SQL("GRANT {} ON {} TO wasteoptima_app").format(sql.SQL(privilege), tables))
        for privilege, key in (("SELECT", "runtime_read_columns"), ("INSERT", "runtime_insert_columns"),
                               ("UPDATE", "runtime_updates")):
            for table, names in policy.SECURITY[key].items():
                columns = sql.SQL(", ").join(map(sql.Identifier, names))
                connection.execute(sql.SQL("GRANT {} ({}) ON {} TO wasteoptima_app").format(
                    sql.SQL(privilege), columns, sql.Identifier("wasteoptima", table)))
    with migrator(ca) as (connection, check):
        assert run_on_verified_connection(connection, apply=False, verify_catalog=check).applied == 7
    with connect_fixture("wasteoptima_app", tls_root=ca) as connection, connection.transaction():
        hosted.read_only_session(connection)
        policy.verify_runtime(connection, admin=ADMIN)
    restored = publish(ca, release)
    assert not restored.created and restored.dataset_id == first.dataset_id and restored.population == "5.000000000000"
    assert counts(ca) == (1, 9, 2, 2, 0, 0, 0, 0, 0, 0)
