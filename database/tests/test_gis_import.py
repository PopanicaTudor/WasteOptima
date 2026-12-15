from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from math import inf, nextafter
from threading import Barrier
from time import sleep
from uuid import UUID

import psycopg
import pytest
from psycopg.types.json import Jsonb

from database.migrate import LOCK_KEY, MigrationError
from database.test_connection import connect_fixture
from scripts import import_gis_dataset as importer
from scripts.gis_manifest import ValidationError
from scripts.tests.gis_fixture import approved, dataset, file_path
from scripts.validate_gis_dataset import generate_candidate, records_summary, validate_approved


def row_counts():
    with connect_fixture("postgres") as connection:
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
                      (SELECT count(*) FROM wasteoptima.vehicle),
                      (SELECT count(*) FROM wasteoptima.disposal_point)"""
        ).fetchone()


def test_verified_import_and_reimport(migrated, dataset, approved):
    first = importer.import_approved(dataset, approved, approved["fingerprint"])
    assert first.created and first.population == "5.000000000000"
    assert (first.artifact_count, first.platform_count, first.cell_count) == (9, 2, 2)
    assert (first.receiving_platforms, first.platforms_without_baseline, first.orphan_baselines) == (2, 0, 0)
    assert row_counts() == (1, 9, 2, 2, 0, 0, 0, 0, 0, 0, 0)
    with connect_fixture("wasteoptima_app") as connection:
        assert connection.execute(
            """SELECT population_cell_id, source_row, source_col, estimated_population, baseline_platform_id
               FROM wasteoptima.population_cell ORDER BY population_cell_id"""
        ).fetchall() == [(6, 1, 1, Decimal("2.500000000000"), 1), (7, 1, 2, Decimal("2.500000000000"), 2)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("UPDATE wasteoptima.collection_platform SET name = 'forbidden'")
    second = importer.import_approved(dataset, approved, approved["fingerprint"])
    assert not second.created and second.dataset_id == first.dataset_id
    assert row_counts() == (1, 9, 2, 2, 0, 0, 0, 0, 0, 0, 0)


@contextmanager
def low_precision_session(login="wasteoptima_migrator"):
    with connect_fixture(login) as connection:
        connection.execute("SET extra_float_digits = 0")
        assert connection.execute("SHOW extra_float_digits").fetchone() == ("0",)
        yield connection


def test_binary_gis_types_with_rounded_text_output():
    floats = (189.65108396297265, 24.123456789012344, 44.123456789012344, 0.12345678901234566)
    other_values = (
        Decimal("377120.929603027188"), 9_000_000_001, 3374, True, "Hârtie și carton",
        b"\x00\xff", {"axis_order": "xy", "required": True},
    )
    query = """SELECT %s::double precision, %s::double precision, %s::double precision, %s::double precision,
                      %s::numeric(20,12), %s::bigint, %s::integer, %s::boolean, %s::text, %s::bytea, %s::jsonb"""
    params = (*floats, *other_values[:-1], Jsonb(other_values[-1]))
    with low_precision_session() as connection:
        text = connection.execute(query, params).fetchone()
        binary = connection.execute(query, params, binary=True).fetchone()
    assert all(original.hex() != rounded.hex() for original, rounded in zip(floats, text[:4], strict=True))
    assert tuple(value.hex() for value in binary[:4]) == tuple(value.hex() for value in floats)
    assert binary[4:] == other_values
    assert tuple(map(type, binary[4:])) == tuple(map(type, other_values))
    assert binary[4].as_tuple() == other_values[0].as_tuple()


def test_publication_and_fresh_reimport_with_rounded_text_output(migrated, dataset, approved):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    results = []
    for created in (True, False):
        with low_precision_session() as connection:
            result = importer.publish_on_verified_connection(connection, release)
            assert result.created is created
            results.append((result.dataset_id, connection.info.backend_pid))
        with low_precision_session("wasteoptima_app") as connection:
            dataset_id = UUID(result.dataset_id)
            platforms = importer._fetch_rows(connection, dataset_id, "collection_platform", importer.PLATFORM_COLUMNS)
            cells = importer._fetch_rows(connection, dataset_id, "population_cell", importer.CELL_COLUMNS)
            assert records_summary(platforms, cells) == approved["records"]
    assert results[0][0] == results[1][0]
    assert results[0][1] != results[1][1]
    assert row_counts()[:4] == (1, 9, 2, 2)


def test_reimport_detects_one_ulp_of_persisted_drift(migrated, dataset, approved):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    with low_precision_session() as connection:
        importer.publish_on_verified_connection(connection, release)
    original = release.platforms[0][2]
    changed = nextafter(original, inf)
    with connect_fixture("postgres") as connection:
        connection.execute(
            "UPDATE wasteoptima.collection_platform SET longitude = %s WHERE source_platform_id = %s",
            (changed, release.platforms[0][0]),
        )
    with low_precision_session() as connection:
        with pytest.raises(importer.PublicationError, match="Persisted platform content differs"):
            importer.publish_on_verified_connection(connection, release)
    with low_precision_session("wasteoptima_app") as connection:
        persisted = connection.execute(
            "SELECT longitude FROM wasteoptima.collection_platform WHERE source_platform_id = %s",
            (release.platforms[0][0],), binary=True,
        ).fetchone()[0]
    assert persisted.hex() == changed.hex()
    assert row_counts()[:4] == (1, 9, 2, 2)


def test_failed_persisted_verification_rolls_back_with_rounded_text_output(migrated, dataset, approved, monkeypatch):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    insert = importer._insert_batch

    def corrupt_inserted_cell(connection, dataset_id, table, columns, records):
        insert(connection, dataset_id, table, columns, records)
        if table == "population_cell":
            changed = connection.execute(
                """UPDATE wasteoptima.population_cell
                   SET estimated_population = estimated_population + 0.000000000001
                   WHERE gis_dataset_id = %s AND population_cell_id = %s""",
                (dataset_id, release.cells[0][0]),
            )
            assert changed.rowcount == 1

    monkeypatch.setattr(importer, "_insert_batch", corrupt_inserted_cell)
    with low_precision_session() as connection:
        with pytest.raises(importer.PublicationError, match="Persisted population cell content differs"):
            importer.publish_on_verified_connection(connection, release)
    assert row_counts() == (0,) * 11


def test_same_label_with_changed_content_rejected(migrated, dataset, approved):
    importer.import_approved(dataset, approved, approved["fingerprint"])
    path = file_path(dataset, "population_cells")
    path.write_bytes(path.read_bytes() + b"\n")
    changed = generate_candidate(dataset, approved["version_label"]).manifest
    assert changed["records"] == approved["records"]
    with pytest.raises(importer.PublicationError, match="conflicts"):
        importer.import_approved(dataset, changed, changed["fingerprint"])
    assert row_counts()[:4] == (1, 9, 2, 2)


def test_invalid_approval_precedes_connection(migrated, dataset, approved, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The importer connected before input validation.")

    monkeypatch.setattr(importer, "connect_fixture", forbidden)
    with pytest.raises(ValidationError, match="fingerprint"):
        importer.import_approved(dataset, approved, "0" * 64)
    file_path(dataset, "roads").unlink()
    with pytest.raises(ValidationError, match="Missing"):
        importer.import_approved(dataset, approved, approved["fingerprint"])
    assert row_counts() == (0,) * 11


def test_pending_schema_refuses_import(fresh, dataset, approved):
    with pytest.raises(MigrationError, match="Pending"):
        importer.import_approved(dataset, approved, approved["fingerprint"])


def test_drifted_schema_refuses_import(migrated, dataset, approved):
    with connect_fixture("postgres") as connection:
        connection.execute("ALTER TABLE wasteoptima.container DROP CONSTRAINT container_cursor_pair")
    with pytest.raises(MigrationError, match="drift"):
        importer.import_approved(dataset, approved, approved["fingerprint"])
    assert row_counts() == (0,) * 11


def test_import_refuses_cross_schema_inheritance(migrated, dataset, approved):
    with connect_fixture("postgres") as connection:
        connection.execute("CREATE TABLE wasteoptima_fixture.import_shadow () INHERITS (wasteoptima.population_cell)")
    with pytest.raises(MigrationError, match="drift.*inheritance.*pg_inherits"):
        importer.import_approved(dataset, approved, approved["fingerprint"])
    assert row_counts() == (0,) * 11


def test_partial_insert_failure_rolls_back(migrated, dataset, approved, monkeypatch):
    real_insert = importer._insert_batch

    def fail_after_one_cell(connection, release, table, columns, records):
        if table != "population_cell":
            return real_insert(connection, release, table, columns, records)
        first = records[0]
        real_insert(connection, release, table, columns, [first, first])

    monkeypatch.setattr(importer, "_insert_batch", fail_after_one_cell)
    with pytest.raises(psycopg.errors.UniqueViolation):
        importer.import_approved(dataset, approved, approved["fingerprint"])
    assert row_counts() == (0,) * 11


@pytest.mark.parametrize(("mutation", "message"), [
    ("DELETE FROM wasteoptima.gis_artifact WHERE artifact_kind = 'boundary'", "artifact"),
    ("UPDATE wasteoptima.gis_artifact SET metadata = '{}' WHERE artifact_kind = 'boundary'", "artifact"),
    ("UPDATE wasteoptima.gis_artifact SET sha256 = decode(repeat('00', 32), 'hex')", "artifact"),
    ("UPDATE wasteoptima.gis_dataset_version SET source_metadata = '{}'", "identity or provenance"),
    ("UPDATE wasteoptima.collection_platform SET longitude = longitude + 0.00001", "platform content"),
    ("UPDATE wasteoptima.collection_platform SET routing_node = routing_node + 100", "platform content"),
    ("UPDATE wasteoptima.population_cell SET estimated_population = estimated_population + 0.000000000001",
     "population cell content"),
    ("UPDATE wasteoptima.population_cell SET baseline_platform_id = 3 - baseline_platform_id",
     "population cell content"),
    ("UPDATE wasteoptima.population_cell SET baseline_distance_m = baseline_distance_m + 1", "population cell content"),
])
def test_corrupt_release_is_refused_without_repair(migrated, dataset, approved, mutation, message):
    importer.import_approved(dataset, approved, approved["fingerprint"])
    with connect_fixture("postgres") as connection:
        connection.execute(mutation)
    before = row_counts()
    with pytest.raises(importer.PublicationError, match=message):
        importer.import_approved(dataset, approved, approved["fingerprint"])
    assert row_counts() == before


def test_concurrent_publication_serializes_identical_releases(migrated, dataset, approved):
    ready = Barrier(2)

    def publish():
        ready.wait(timeout=10)
        return importer.import_approved(dataset, approved, approved["fingerprint"])

    with ThreadPoolExecutor(max_workers=2) as pool, connect_fixture("postgres") as blocker:
        with blocker.transaction():
            blocker.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (importer.PUBLICATION_LOCK,))
            jobs = [pool.submit(publish) for _ in range(2)]
            for _ in range(200):
                waiting = blocker.execute(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
                ).fetchone()[0]
                if waiting == 2:
                    break
                sleep(0.03)
            assert waiting == 2
        results = [job.result(timeout=15) for job in jobs]
    assert sorted(result.created for result in results) == [False, True]
    assert len({result.dataset_id for result in results}) == 1
    assert row_counts() == (1, 9, 2, 2, 0, 0, 0, 0, 0, 0, 0)


def test_import_waits_for_exclusive_migration_lock(migrated, dataset, approved):
    with ThreadPoolExecutor(max_workers=1) as pool, connect_fixture("postgres") as blocker:
        with blocker.transaction():
            blocker.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (LOCK_KEY,))
            job = pool.submit(importer.import_approved, dataset, approved, approved["fingerprint"])
            for _ in range(200):
                waiting = blocker.execute(
                    "SELECT EXISTS (SELECT FROM pg_locks WHERE locktype = 'advisory' AND mode = 'ShareLock' AND NOT granted)"
                ).fetchone()[0]
                if waiting:
                    break
                sleep(0.03)
            assert waiting
        assert job.result(timeout=15).created
