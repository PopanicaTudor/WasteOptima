"""Initialize and persist telemetry as the restricted runtime role."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from database.migrate import LOCK_KEY

from .contract import InvalidTelemetry, Telemetry, load_snapshot, require


_RUN = """
    SELECT status, sim_start_at, horizon_ms, telemetry_interval_ms, threshold_basis_points
    FROM wasteoptima.simulation_run WHERE run_id = %s
"""

_CONTAINER = """
    SELECT fraction_code, capacity_ml, run_platform_id, last_sequence
    FROM wasteoptima.container WHERE run_id = %s AND container_id = %s
"""

_VEHICLE = """
    SELECT fraction_code, capacity_ml, last_sequence
    FROM wasteoptima.vehicle WHERE run_id = %s AND vehicle_id = %s
"""


def _initialize(cursor, snapshot: dict):
    scenario, run = snapshot["scenario"], snapshot["run"]
    gis_id = snapshot["gis_dataset_id"]
    release = cursor.execute(
        "SELECT version_label FROM wasteoptima.gis_dataset_version WHERE gis_dataset_id = %s", (gis_id,),
    ).fetchone()
    require(release is not None and release["version_label"] == snapshot["version_label"], "Snapshot GIS release is unknown.")
    config = Jsonb(run["config_snapshot"])
    fingerprint = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).digest()
    cursor.execute(
        """INSERT INTO wasteoptima.simulation_scenario (scenario_id, gis_dataset_id, name, configuration)
           VALUES (%s, %s, %s, %s)""",
        (scenario["scenario_id"], gis_id, scenario["name"], config),
    )
    cursor.execute(
        """INSERT INTO wasteoptima.simulation_run
               (run_id, scenario_id, gis_dataset_id, strategy, seed, sim_start_at, simulated_at, horizon_ms,
                telemetry_interval_ms, threshold_basis_points, config_snapshot, algorithm_versions,
                input_fingerprint, status, initialized_at)
           VALUES (%(run_id)s, %(scenario_id)s, %(gis_dataset_id)s, %(strategy)s, %(seed)s,
                   %(sim_start_at)s, %(simulated_at)s, %(horizon_ms)s, %(telemetry_interval_ms)s,
                   %(threshold_basis_points)s, %(config_snapshot)s, %(algorithm_versions)s,
                   %(input_fingerprint)s, 'initialized', now())""",
        run | {"gis_dataset_id": gis_id, "config_snapshot": config,
               "algorithm_versions": Jsonb(run["algorithm_versions"]), "input_fingerprint": fingerprint},
    )
    scope = {"run_id": run["run_id"]}
    cursor.executemany(
        """INSERT INTO wasteoptima.run_platform
               (run_id, run_platform_id, gis_dataset_id, reference_platform_id, logical_key,
                label, longitude, latitude, routing_node, is_active)
           VALUES (%(run_id)s, %(run_platform_id)s, %(gis_dataset_id)s, %(reference_platform_id)s,
                   %(logical_key)s, %(label)s, %(longitude)s, %(latitude)s, %(routing_node)s, %(is_active)s)""",
        (row | scope | {"gis_dataset_id": gis_id} for row in snapshot["platforms"]),
    )
    cursor.executemany(
        """INSERT INTO wasteoptima.container
               (run_id, container_id, run_platform_id, fraction_code, capacity_ml, initial_volume_ml,
                volume_ml, excess_generated_ml, status)
           VALUES (%(run_id)s, %(container_id)s, %(run_platform_id)s, %(fraction_code)s, %(capacity_ml)s,
                   %(initial_volume_ml)s, %(volume_ml)s, %(excess_generated_ml)s, %(status)s)""",
        (row | scope for row in snapshot["containers"]),
    )
    cursor.executemany(
        """INSERT INTO wasteoptima.vehicle
               (run_id, vehicle_id, logical_key, fraction_code, capacity_ml, initial_load_ml, load_ml,
                initial_node, longitude, latitude, distance_travelled_mm, status)
           VALUES (%(run_id)s, %(vehicle_id)s, %(logical_key)s, %(fraction_code)s, %(capacity_ml)s,
                   %(initial_load_ml)s, %(load_ml)s, %(initial_node)s, %(longitude)s, %(latitude)s,
                   %(distance_travelled_mm)s, %(status)s)""",
        (row | scope for row in snapshot["vehicles"]),
    )


def _telemetry_horizon(run: dict, message: Telemetry):
    require(run["status"] in ("initialized", "running", "completed"), "The run does not accept telemetry.")
    interval, horizon = run["telemetry_interval_ms"], run["horizon_ms"]
    require(message.sequence <= (horizon + interval - 1) // interval, "Sequence exceeds the run horizon.")
    start = run["sim_start_at"]
    require(message.simulated_at == start + timedelta(milliseconds=min(interval * message.sequence, horizon)),
            "Timestamp does not match the run clock and sequence.")
    return start + timedelta(milliseconds=horizon)


def _insert_history(cursor, message: Telemetry) -> bool:
    values = (message.message_id, message.run_id, message.entity_type, message.entity_id, message.sequence,
              message.simulated_at, Jsonb(message.payload))
    if cursor.execute(
        """INSERT INTO wasteoptima.telemetry
               (message_id, run_id, entity_type, entity_id, sequence, simulated_at, payload)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT DO NOTHING RETURNING message_id""", values,
    ).fetchone():
        return True
    duplicate = cursor.execute(
        """SELECT 1 FROM wasteoptima.telemetry WHERE message_id = %s AND run_id = %s
             AND entity_type = %s AND entity_id = %s AND sequence = %s AND simulated_at = %s AND payload = %s""",
        values,
    ).fetchone()
    require(duplicate is not None, "Conflicting telemetry message ID or sequence.")
    return False


def _update_entity(cursor, message: Telemetry):
    state = message.payload | {
        "run_id": message.run_id, "entity_id": message.entity_id, "sequence": message.sequence,
        "simulated_at": message.simulated_at,
    }
    if message.entity_type == "container":
        cursor.execute(
            """UPDATE wasteoptima.container
               SET volume_ml = %(volume_ml)s, excess_generated_ml = %(excess_generated_ml)s, status = %(status)s,
                   last_sequence = %(sequence)s, last_simulated_at = %(simulated_at)s
               WHERE run_id = %(run_id)s AND container_id = %(entity_id)s""", state,
        )
    else:
        cursor.execute(
            """UPDATE wasteoptima.vehicle
               SET longitude = %(longitude)s, latitude = %(latitude)s, load_ml = %(load_ml)s,
                   distance_travelled_mm = %(distance_travelled_mm)s, status = %(status)s,
                   last_sequence = %(sequence)s, last_simulated_at = %(simulated_at)s
               WHERE run_id = %(run_id)s AND vehicle_id = %(entity_id)s""", state,
        )


def _advance_run(cursor, message: Telemetry, horizon):
    completed = False
    if message.simulated_at == horizon:
        completed = cursor.execute(
            """SELECT NOT EXISTS (
                   SELECT 1 FROM wasteoptima.container WHERE run_id = %s
                     AND (last_simulated_at IS NULL OR last_simulated_at < %s)
               ) AND NOT EXISTS (
                   SELECT 1 FROM wasteoptima.vehicle WHERE run_id = %s
                     AND (last_simulated_at IS NULL OR last_simulated_at < %s)
               ) AS completed""",
            (message.run_id, horizon, message.run_id, horizon),
        ).fetchone()["completed"]
    cursor.execute(
        """UPDATE wasteoptima.simulation_run SET simulated_at = GREATEST(simulated_at, %s),
               state_version = state_version + 1, status = %s,
               ended_at = CASE WHEN %s THEN GREATEST(now(), initialized_at) ELSE NULL END
           WHERE run_id = %s""",
        (message.simulated_at, "completed" if completed else "running", completed, message.run_id),
    )


def persist(connection, snapshot_dir: Path, message: Telemetry) -> str:
    """Return only after commit. A database failure leaves the delivery unacknowledged."""
    try:
        with connection.transaction(), connection.cursor(row_factory=dict_row, binary=True) as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            cursor.execute("SET LOCAL statement_timeout = '15s'")
            cursor.execute("SELECT pg_catalog.pg_advisory_xact_lock_shared(%s::bigint)", (LOCK_KEY,))
            # Use a separate lock namespace to serialize initialization and updates per run.
            cursor.execute("SELECT pg_catalog.pg_advisory_xact_lock(82512, pg_catalog.hashtext(%s))",
                           (str(message.run_id),))
            run = cursor.execute(_RUN, (message.run_id,)).fetchone()
            if run is None:
                _initialize(cursor, load_snapshot(snapshot_dir, message.run_id))
                run = cursor.execute(_RUN, (message.run_id,)).fetchone()

            horizon = _telemetry_horizon(run, message)
            payload = message.payload
            query = _CONTAINER if message.entity_type == "container" else _VEHICLE
            entity = cursor.execute(query, (message.run_id, message.entity_id)).fetchone()
            require(entity is not None, "Telemetry entity does not belong to the run.")
            require(entity["fraction_code"] == payload["fraction"] and entity["capacity_ml"] == payload["capacity_ml"],
                    "Telemetry fraction or capacity does not match the entity.")
            if message.entity_type == "container":
                require(str(entity["run_platform_id"]) == payload["run_platform_id"], "Container platform does not match.")
                at_threshold = payload["volume_ml"] * 10000 >= entity["capacity_ml"] * run["threshold_basis_points"]
                require(payload["threshold_reached"] == at_threshold, "Container threshold does not match its volume.")

            if not _insert_history(cursor, message):
                return "duplicate"
            if entity["last_sequence"] is not None and message.sequence <= entity["last_sequence"]:
                return "historical"
            require(run["status"] != "completed", "Completed run cannot advance.")
            _update_entity(cursor, message)
            _advance_run(cursor, message, horizon)
            return "applied"
    except (psycopg.IntegrityError, psycopg.DataError):
        raise InvalidTelemetry("Telemetry or snapshot violates a database constraint.") from None
