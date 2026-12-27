"""Read a committed run and its entities from one PostgreSQL snapshot."""

from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

from psycopg.rows import dict_row

from backend.app import read_queries


SCHEMA_VERSION = 1


@contextmanager
def snapshot(connection):
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        connection.execute("SET LOCAL search_path = pg_catalog, pg_temp")
        connection.execute("SET LOCAL statement_timeout = '8s'")
        yield


def read_versions(connection) -> dict[UUID, int]:
    with snapshot(connection):
        return dict(connection.execute(
            "SELECT run_id, state_version FROM wasteoptima.simulation_run ORDER BY run_id",
        ).fetchall())


def _wire_row(row: dict) -> dict:
    result = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            result[key] = value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        elif isinstance(value, UUID):
            result[key] = str(value)
        elif value is not None:
            result[key] = value
    return result


def read_run(connection, run_id: UUID) -> dict | None:
    with snapshot(connection), connection.cursor(row_factory=dict_row, binary=True) as cursor:
        run = cursor.execute(read_queries.RUN, (run_id,)).fetchone()
        if run is None:
            return None
        container_rows = cursor.execute(read_queries.CONTAINERS, (run_id,)).fetchall()
        vehicle_rows = cursor.execute(read_queries.VEHICLES, (run_id,)).fetchall()

    data = _wire_row(run)
    data["schema_version"] = SCHEMA_VERSION
    data["simulated_time"] = data.pop("simulated_at")
    threshold = data["threshold_basis_points"]
    containers, vehicles, alerts = {}, {}, {}
    for row in container_rows:
        if row["container_id"] is None:
            continue
        item = _wire_row(row)
        fill = int(item["volume_ml"]) * 10_000 // int(item["capacity_ml"])
        item["fill_basis_points"] = fill
        item["threshold_reached"] = fill >= threshold
        containers[item["container_id"]] = item
        if item["threshold_reached"]:
            alert = {key: item[key] for key in ("container_id", "run_platform_id", "fraction_code",
                                               "volume_ml", "capacity_ml", "fill_basis_points")}
            if "last_simulated_at" in item:
                alert["last_simulated_at"] = item["last_simulated_at"]
            alerts[item["container_id"]] = alert | {"type": "fill_threshold", "threshold_basis_points": threshold}

    for row in vehicle_rows:
        if row["vehicle_id"] is None:
            continue
        item = _wire_row(row)
        item["load_basis_points"] = int(item["load_ml"]) * 10_000 // int(item["capacity_ml"])
        vehicles[item["vehicle_id"]] = item

    # RTDB omits empty children. Build the canonical wire shape before comparing versions.
    for key, items in (("containers", containers), ("vehicles", vehicles), ("active_alerts", alerts)):
        if items:
            data[key] = items
    data["live_metrics"] = {
        "container_count": len(containers),
        "vehicle_count": len(vehicles),
        "active_alert_count": len(alerts),
        "full_container_count": sum(item["fill_basis_points"] == 10_000 for item in containers.values()),
        "waste_volume_ml": str(sum(int(item["volume_ml"]) for item in containers.values())),
        "excess_generated_ml": str(sum(int(item["excess_generated_ml"]) for item in containers.values())),
        "vehicle_load_ml": str(sum(int(item["load_ml"]) for item in vehicles.values())),
        "distance_travelled_mm": str(sum(int(item["distance_travelled_mm"]) for item in vehicles.values())),
    }
    return data
