import hashlib
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg
import pytest

from database.catalog import capture_catalog
from database.migrate import FRACTIONS, LOCK_KEY, MIGRATIONS, MigrationError, read_status, run_migrations
from database.test_connection import TestConnectionError, connect_fixture

TABLES = {
    "schema_migration", "gis_dataset_version", "gis_artifact", "collection_platform",
    "population_cell", "simulation_scenario", "simulation_run", "run_platform",
    "population_assignment", "waste_fraction", "container", "vehicle", "disposal_point",
    "collection_request", "route", "route_stop", "collection_operation", "telemetry",
}
RUNTIME_READS = {
    "collection_platform", "collection_request", "container", "gis_artifact", "gis_dataset_version", "population_cell",
    "route", "route_stop", "run_platform", "simulation_run", "telemetry", "vehicle", "waste_fraction",
}


def test_inventory_ownership_checksums_and_rerun(fresh):
    assert (read_status().applied, read_status().pending) == (0, 7)
    assert run_migrations().applied_now == 7
    assert (read_status().applied, read_status().pending) == (7, 0)
    assert run_migrations().applied_now == 0
    with connect_fixture() as connection, connection.transaction():
        assert connection.execute("SELECT session_user, current_user").fetchone() == (
            "wasteoptima_migrator", "wasteoptima_migrator",
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
            connection.execute("SELECT * FROM wasteoptima.schema_migration")
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        assert connection.execute("SELECT session_user, current_user").fetchone() == (
            "wasteoptima_migrator", "wasteoptima_owner",
        )
        rows = connection.execute(
            "SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'wasteoptima'"
        ).fetchall()
        assert {name for name, _ in rows} == TABLES
        assert {owner for _, owner in rows} == {"wasteoptima_owner"}
        ledger = connection.execute(
            "SELECT filename, checksum FROM wasteoptima.schema_migration ORDER BY version"
        ).fetchall()
        assert ledger == [
            (path.name, hashlib.sha256(path.read_bytes()).digest()) for path in sorted(MIGRATIONS.glob("*.sql"))
        ]
        assert connection.execute("SHOW server_version_num").fetchone()[0].startswith("17")
        assert connection.execute("SELECT count(*) FROM pg_extension WHERE extname = 'postgis'").fetchone() == (0,)
        with connection.transaction(force_rollback=True):
            connection.execute("CREATE FUNCTION wasteoptima.fixture_fn() RETURNS integer LANGUAGE sql AS 'SELECT 1'")
            assert connection.execute(
                "SELECT has_function_privilege('wasteoptima_app', 'wasteoptima.fixture_fn()', 'EXECUTE')"
            ).fetchone() == (False,)


def test_runtime_permissions(migrated):
    with connect_fixture("wasteoptima_app") as connection:
        assert connection.execute(
            'SELECT * FROM wasteoptima.waste_fraction ORDER BY fraction_code COLLATE "C"'
        ).fetchall() == list(FRACTIONS)
        for table in sorted(RUNTIME_READS - {"waste_fraction"}):
            assert connection.execute(f"SELECT count(*) FROM wasteoptima.{table}").fetchone() == (0,)
        for table in sorted(TABLES - RUNTIME_READS):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(f"SELECT * FROM wasteoptima.{table}")
        for query in (
            "SET ROLE wasteoptima_owner", "CREATE TABLE wasteoptima.forbidden (id integer)",
            "CREATE SCHEMA forbidden", "CREATE TEMP TABLE forbidden (id integer)",
            "UPDATE wasteoptima.waste_fraction SET display_name = 'x'",
            "UPDATE wasteoptima.container SET capacity_ml = 1 WHERE false",
            "DELETE FROM wasteoptima.simulation_run WHERE false",
            "DELETE FROM wasteoptima.telemetry WHERE false",
            "UPDATE wasteoptima.telemetry SET payload = '{}' WHERE false",
            "UPDATE wasteoptima.route SET status = 'active' WHERE false",
            "UPDATE wasteoptima.route_stop SET status = 'done' WHERE false",
            "UPDATE wasteoptima.collection_request SET priority = 1 WHERE false",
            "INSERT INTO wasteoptima.route (activated_sim_at) SELECT now() WHERE false",
            "INSERT INTO wasteoptima.collection_platform (name) SELECT 'forbidden' WHERE false",
            "SELECT incident_details, command_id FROM wasteoptima.collection_operation",
            "SELECT confirmation_message_id FROM wasteoptima.collection_operation",
            "UPDATE wasteoptima.collection_operation SET status = 'succeeded' WHERE false",
            "INSERT INTO wasteoptima.collection_operation (operation_id) SELECT NULL WHERE false",
            "DELETE FROM wasteoptima.collection_operation WHERE false",
            "TRUNCATE wasteoptima.gis_dataset_version",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(query)


@pytest.mark.parametrize(("change", "error"), [
    ("checksum", "checksum"),
    ("rename", "filename"),
    ("missing_last", "ahead"),
    ("missing_first", "consecutive"),
    ("gap", "consecutive"),
    ("duplicate_version", "consecutive"),
])
def test_local_history_mismatch(migrated, tmp_path, change, error):
    for path in MIGRATIONS.glob("*.sql"):
        shutil.copyfile(path, tmp_path / path.name)
    first, second, *_, last = sorted(tmp_path.glob("*.sql"))
    if change == "checksum":
        first.write_bytes(first.read_bytes() + b"\n-- Valid source with a changed checksum.\n")
    elif change == "rename":
        first.rename(tmp_path / "0001_renamed.sql")
    elif change == "missing_last":
        last.unlink()
    elif change == "missing_first":
        first.unlink()
    elif change == "gap":
        second.rename(tmp_path / "0007_gap.sql")
    else:
        shutil.copyfile(first, tmp_path / "0001_duplicate.sql")
    with pytest.raises(MigrationError, match=error):
        run_migrations(migration_dir=tmp_path)
    assert read_status().applied == 7


@pytest.mark.parametrize(("ddl", "error"), [
    ("ALTER TABLE wasteoptima.container DROP CONSTRAINT container_cursor_pair", "drift.*container"),
    ("CREATE VIEW wasteoptima.unexpected AS SELECT 1 AS id", "drift.*unexpected"),
    ("CREATE TYPE wasteoptima.unexpected AS ENUM ('x')", "drift.*namespace_objects"),
    ("DROP INDEX wasteoptima.collection_operation_one_open", "drift.*collection_operation"),
    ("ALTER TABLE wasteoptima.schema_migration ADD COLUMN unexpected text", "ledger structure"),
    ("GRANT SELECT ON wasteoptima.simulation_scenario TO wasteoptima_app", "drift.*simulation_scenario"),
    ("REVOKE SELECT ON wasteoptima.simulation_run FROM wasteoptima_app", "drift.*simulation_run"),
    ("ALTER TABLE wasteoptima.container DISABLE TRIGGER ALL", "drift.*container"),
    (
        "CREATE TABLE wasteoptima_fixture.external_parent (LIKE wasteoptima.population_cell INCLUDING CONSTRAINTS); "
        "ALTER TABLE wasteoptima.population_cell INHERIT wasteoptima_fixture.external_parent",
        "drift.*inheritance.*pg_inherits",
    ),
    (
        "CREATE TABLE wasteoptima_fixture.partition_parent (id integer) PARTITION BY RANGE (id); "
        "CREATE TABLE wasteoptima.drift_partition PARTITION OF wasteoptima_fixture.partition_parent DEFAULT",
        "drift.*partitioning.*pg_inherits",
    ),
])
def test_catalog_drift_with_unchanged_ledger(migrated, ddl, error):
    with connect_fixture("postgres") as connection:
        history = "SELECT version, filename, checksum FROM wasteoptima.schema_migration ORDER BY version"
        before = connection.execute(history).fetchall()
        connection.execute(ddl)
        assert connection.execute(history).fetchall() == before
    for operation in (read_status, run_migrations):
        with pytest.raises(MigrationError, match=error):
            operation()


def test_external_child_of_population_cell_is_detected_with_unchanged_catalog(migrated):
    history = "SELECT * FROM wasteoptima.schema_migration ORDER BY version"
    with connect_fixture("postgres") as connection:
        before = capture_catalog(connection)
        applied = connection.execute(history).fetchall()
        connection.execute("CREATE TABLE wasteoptima_fixture.inheritance_shadow () INHERITS (wasteoptima.population_cell)")
        plan = connection.execute("EXPLAIN SELECT * FROM wasteoptima.population_cell").fetchall()
        assert any("inheritance_shadow" in line for (line,) in plan)
        assert capture_catalog(connection) == before
        assert connection.execute(history).fetchall() == applied
    for operation in (read_status, run_migrations):
        with pytest.raises(MigrationError, match="drift.*inheritance.*pg_inherits"):
            operation()


def test_inheritance_outside_application_schema_is_allowed(migrated):
    with connect_fixture("postgres") as connection, connection.transaction():
        connection.execute("CREATE TABLE wasteoptima_fixture.unrelated_parent (id integer)")
        connection.execute("CREATE TABLE wasteoptima_fixture.unrelated_child () INHERITS (wasteoptima_fixture.unrelated_parent)")
    assert read_status().pending == 0
    assert run_migrations().applied_now == 0


def test_database_ahead_of_bundled_files(migrated):
    with connect_fixture("postgres") as connection:
        connection.execute(
            "INSERT INTO wasteoptima.schema_migration (version, filename, checksum) VALUES (8, %s, %s)",
            ("0008_fixture.sql", bytes(32)),
        )
    with pytest.raises(MigrationError, match="ahead"):
        read_status()


def test_versioned_catalog_for_partial_history(fresh, tmp_path):
    shutil.copyfile(MIGRATIONS / "0001_gis_reference.sql", tmp_path / "0001_gis_reference.sql")
    assert run_migrations(migration_dir=tmp_path).applied_now == 1
    status = read_status()
    assert (status.applied, status.pending) == (1, 6)
    assert run_migrations().applied_now == 6
    assert read_status().pending == 0


def test_unexpected_nonempty_fresh_database(fresh):
    with connect_fixture("postgres") as connection:
        connection.execute("CREATE TABLE wasteoptima.unexpected (id integer)")
    with pytest.raises(MigrationError, match="drift"):
        run_migrations()


def test_failing_second_migration_rolls_back_first(fresh, tmp_path):
    for path in MIGRATIONS.glob("*.sql"):
        shutil.copyfile(path, tmp_path / path.name)
    second = tmp_path / "0002_simulation_core.sql"
    second.write_bytes(second.read_bytes() + b"\nCREATE TABLE wasteoptima.schema_migration (id integer);\n")
    with pytest.raises(psycopg.errors.DuplicateTable):
        run_migrations(migration_dir=tmp_path)
    assert read_status().applied == 0
    with connect_fixture("postgres") as connection:
        assert connection.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'wasteoptima'"
        ).fetchone() == (0,)


@pytest.mark.parametrize("unsupported", [
    "COMMIT;", "END;", "ROLLBACK;", "BEGIN;", "VACUUM;", "CREATE INDEX CONCURRENTLY x ON wasteoptima.y (id);",
    r"\i other.sql", "CREATE TABLE wasteoptima.x (val text); /* nested comment */ COMMIT;",
    "GRANT UPDATE ON wasteoptima.container TO wasteoptima_app;",
    "GRANT DELETE ON wasteoptima.telemetry TO wasteoptima_app;",
])
def test_rejects_unsupported_migration_sql(tmp_path, unsupported):
    (tmp_path / "0001_bad.sql").write_bytes(unsupported.encode())
    with pytest.raises(MigrationError, match="Unsupported"):
        run_migrations(migration_dir=tmp_path)


def test_concurrent_migration_waits_and_rechecks_fresh_state(fresh):
    with ThreadPoolExecutor(max_workers=2) as pool, connect_fixture("postgres") as blocker:
        with blocker.transaction():
            blocker.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (LOCK_KEY,))
            jobs = [pool.submit(run_migrations) for _ in range(2)]
            for _ in range(100):
                waiting = blocker.execute(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
                ).fetchone()[0]
                if waiting == 2:
                    break
                time.sleep(0.03)
            assert waiting == 2
        assert sorted(job.result(timeout=20).applied_now for job in jobs) == [0, 7]
    assert read_status().pending == 0


@pytest.mark.parametrize(("key", "value", "message"), [
    ("WASTEOPTIMA_TEST_HOST", "", "private"),
    ("WASTEOPTIMA_TEST_HOST", "db.example.invalid", "private"),
    ("WASTEOPTIMA_TEST_HOST", "127.0.0.1", "outside"),
    ("WASTEOPTIMA_TEST_HOST", "8.8.8.8", "outside"),
    ("WASTEOPTIMA_TEST_HOST", "172.20.0.2,172.20.0.3", "private"),
    ("WASTEOPTIMA_TEST_DATABASE", None, "Missing"),
    ("PGHOSTADDR", "172.20.0.2", "Ambient"),
    ("PGSERVICE", "invalid", "Ambient"),
    ("PGOPTIONS", "-c role=postgres", "Ambient"),
    ("DATABASE_URL", "postgresql://db.example.invalid/not-a-fixture", "Ambient"),
])
def test_unsafe_configuration_rejected_before_connection(monkeypatch, key, value, message):
    def forbidden(*args, **kwargs):
        pytest.fail("No network connection should be attempted.")

    monkeypatch.setattr(psycopg, "connect", forbidden)
    if value is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, value)
    with pytest.raises(TestConnectionError, match=message), connect_fixture():
        pytest.fail("The guard yielded a writing connection.")


def test_wrong_fixture_identity(monkeypatch):
    monkeypatch.setenv("WASTEOPTIMA_TEST_NONCE", "0" * 64)
    with pytest.raises(TestConnectionError, match="identity does not match"), connect_fixture():
        pytest.fail("The guard yielded a writing connection.")


def test_effective_libpq_redirection_refused(monkeypatch):
    @contextmanager
    def redirected(**params):
        assert params["host"] == params["hostaddr"]
        yield SimpleNamespace(info=SimpleNamespace(
            host=params["host"], hostaddr="172.16.0.99", port=params["port"],
            dbname=params["dbname"], user=params["user"],
        ))

    monkeypatch.setattr(psycopg, "connect", redirected)
    with pytest.raises(TestConnectionError, match="Effective libpq"), connect_fixture():
        pytest.fail("The guard accepted a redirected connection.")
