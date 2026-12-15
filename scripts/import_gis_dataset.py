"""Publish and verify an approved GIS reference release on the disposable database."""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from database.migrate import MigrationError, enter_migration_transaction, require_current_schema, run_migrations
from database.test_connection import TestConnectionError, connect_fixture

from .gis_manifest import ValidationError, canonical_bytes, parse_json
from .validate_gis_dataset import records_summary, validate_approved


PUBLICATION_LOCK = 731664195051305994
ARTIFACT_COLUMNS = ("artifact_kind", "relative_path", "format", "crs", "byte_size", "sha256", "metadata")
PLATFORM_COLUMNS = ("source_platform_id", "name", "longitude", "latitude", "nearest_node", "routing_node",
                    "nearest_node_in_scc", "road_distance_m", "routable_road_distance_m", "routing_node_distance_m")
CELL_COLUMNS = ("population_cell_id", "source_row", "source_col", "longitude", "latitude",
                "estimated_population", "baseline_platform_id", "baseline_distance_m")


class PublicationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ImportResult:
    dataset_id: str
    created: bool
    artifact_count: int
    platform_count: int
    cell_count: int
    population: str
    receiving_platforms: int
    platforms_without_baseline: int
    orphan_baselines: int


def _artifact_rows(manifest):
    return [
        (entry["role"], entry["path"], entry["format"], entry["crs"], entry["byte_size"],
         bytes.fromhex(entry["sha256"]), {"axis_order": entry["axis_order"], "required": entry["required"]})
        for entry in manifest["artifacts"]
    ]


def _metadata(manifest):
    return {key: manifest[key] for key in ("source_grid", "normalization", "provenance")}


def _columns(columns):
    return sql.SQL(", ").join(map(sql.Identifier, columns))


def _insert_batch(connection, dataset, table, columns, records):
    query = sql.SQL("INSERT INTO wasteoptima.{} ({}) VALUES ({})").format(
        sql.Identifier(table),
        _columns(("gis_dataset_id", *columns)),
        sql.SQL(", ").join(sql.Placeholder() for _ in range(len(columns) + 1)),
    )
    with connection.cursor() as cursor:
        cursor.executemany(query, ((dataset, *record) for record in records))


def _fetch_rows(connection, dataset, table, columns):
    query = sql.SQL("SELECT {} FROM wasteoptima.{} WHERE gis_dataset_id = %s ORDER BY {}").format(
        _columns(columns), sql.Identifier(table), sql.Identifier(columns[0]),
    )
    # Binary float results preserve the exact values used in canonical record hashes.
    return connection.execute(query, (dataset,), binary=True).fetchall()


def _artifact_identity(rows):
    return {row[0]: (*row[1:6], canonical_bytes(row[6])) for row in rows}


def _verify_persisted(connection, dataset, release, *, created):
    manifest = release.manifest
    row = connection.execute(
        """SELECT version_label, manifest_version, fingerprint, source_metadata
           FROM wasteoptima.gis_dataset_version WHERE gis_dataset_id = %s""", (dataset,),
    ).fetchone()
    if (row is None or row[:3] != (manifest["version_label"], manifest["manifest_version"],
                                  bytes.fromhex(manifest["fingerprint"]))
            or canonical_bytes(row[3]) != canonical_bytes(_metadata(manifest))):
        raise PublicationError("Persisted dataset identity or provenance disagrees with the approved release.")
    artifacts = _fetch_rows(connection, dataset, "gis_artifact", ARTIFACT_COLUMNS)
    if _artifact_identity(artifacts) != _artifact_identity(_artifact_rows(manifest)):
        raise PublicationError("Persisted artifact inventory, hashes or metadata differ from the approved release.")
    platforms = _fetch_rows(connection, dataset, "collection_platform", PLATFORM_COLUMNS)
    cells = _fetch_rows(connection, dataset, "population_cell", CELL_COLUMNS)
    summary = records_summary(platforms, cells)
    if summary["platform_sha256"] != manifest["records"]["platform_sha256"]:
        raise PublicationError("Persisted platform content differs from the approved release.")
    if summary != manifest["records"]:
        raise PublicationError("Persisted population cell content differs from the approved release.")
    total, receiving, orphans = connection.execute(
        """SELECT SUM(c.estimated_population), COUNT(DISTINCT p.source_platform_id),
                  COUNT(*) FILTER (WHERE p.source_platform_id IS NULL)
           FROM wasteoptima.population_cell c
           LEFT JOIN wasteoptima.collection_platform p
               ON (p.gis_dataset_id, p.source_platform_id) = (c.gis_dataset_id, c.baseline_platform_id)
           WHERE c.gis_dataset_id = %s""", (dataset,),
    ).fetchone()
    if (format(total, ".12f") != summary["population"] or orphans
            or receiving != release.observations["receiving_platforms"]):
        raise PublicationError("Persisted population total or baseline relationships differ from the approved release.")
    return ImportResult(str(dataset), created, len(artifacts), len(platforms), len(cells),
                        summary["population"], receiving, len(platforms) - receiving, orphans)


def publish_on_verified_connection(connection, release, *, migrations=None, verify_catalog=None):
    manifest = release.manifest
    label, digest = manifest["version_label"], bytes.fromhex(manifest["fingerprint"])
    with connection.transaction():
        # Lock order: shared migration lock first, exclusive GIS publication lock second.
        enter_migration_transaction(connection, read_only=False, shared_lock=True)
        if verify_catalog is None:
            require_current_schema(connection, migrations=migrations)
        else:
            require_current_schema(connection, migrations=migrations, verify_catalog=verify_catalog)
        connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (PUBLICATION_LOCK,))
        matches = connection.execute(
            """SELECT gis_dataset_id, version_label, fingerprint FROM wasteoptima.gis_dataset_version
               WHERE version_label = %s OR fingerprint = %s""", (label, digest),
        ).fetchall()
        if matches:
            if len(matches) != 1 or matches[0][1:] != (label, digest):
                raise PublicationError("Release label or fingerprint conflicts with a published version.")
            return _verify_persisted(connection, matches[0][0], release, created=False)

        dataset = uuid4()
        connection.execute(
            """INSERT INTO wasteoptima.gis_dataset_version
               (gis_dataset_id, version_label, manifest_version, fingerprint, source_metadata)
               VALUES (%s, %s, %s, %s, %s)""",
            (dataset, label, manifest["manifest_version"], digest, Jsonb(_metadata(manifest))),
        )
        _insert_batch(connection, dataset, "gis_artifact", ARTIFACT_COLUMNS,
                      ((*row[:6], Jsonb(row[6])) for row in _artifact_rows(manifest)))
        _insert_batch(connection, dataset, "collection_platform", PLATFORM_COLUMNS, release.platforms)
        _insert_batch(connection, dataset, "population_cell", CELL_COLUMNS, release.cells)
        return _verify_persisted(connection, dataset, release, created=True)


def _publish(release):
    with connect_fixture() as connection:
        return publish_on_verified_connection(connection, release)


def import_approved(root, manifest, expected_fingerprint):
    return _publish(validate_approved(root, manifest, expected_fingerprint))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--fingerprint", required=True, help="Explicitly approved for this disposable fixture.")
    parser.add_argument("--initialize-fixture", action="store_true", help="Run the explicit fixture migrations first.")
    parser.add_argument("--verify-reimport", action="store_true", help="Verify a second import in the same fixture.")
    args = parser.parse_args()
    try:
        # Approve and validate all bytes before even an optional fixture migration.
        manifest = parse_json(args.manifest.read_bytes())
        release = validate_approved(args.root, manifest, args.fingerprint)
        if args.initialize_fixture:
            run_migrations()
        result = _publish(release)
        print(json.dumps(asdict(result), indent=2))
        if args.verify_reimport:
            result = import_approved(args.root, manifest, args.fingerprint)
            if result.created:
                raise PublicationError("Reimport unexpectedly created another GIS release.")
            print(json.dumps(asdict(result), indent=2))
    except (ValidationError, PublicationError, MigrationError, TestConnectionError, OSError) as error:
        print(f"GIS import refused: {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"Disposable PostgreSQL operation failed ({error.sqlstate or 'connection error'}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
