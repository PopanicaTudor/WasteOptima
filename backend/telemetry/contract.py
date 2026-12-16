"""Validation for version 1 T11 messages and initialization snapshots."""

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from simulator.simulation import BIGINT_MAX, FRACTIONS


CONTAINER_STATES = ("available", "out_of_service")
VEHICLE_STATES = ("idle", "travelling", "collecting", "unloading", "unavailable")


class InvalidTelemetry(ValueError):
    """A permanent validation failure with a message safe to log."""


def require(condition, message):
    if not condition:
        raise InvalidTelemetry(message)


def _unique_pairs(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, "Duplicate JSON field.")
        fields[key] = value
    return fields


def _bad_constant(_value):
    raise InvalidTelemetry("Nonfinite JSON number.")


def _finite_float(value):
    number = float(value)
    require(math.isfinite(number), "Nonfinite JSON number.")
    return number


def _json_object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_pairs, parse_constant=_bad_constant, parse_float=_finite_float)
    except InvalidTelemetry:
        raise
    except (ValueError, RecursionError):
        raise InvalidTelemetry("Invalid JSON.") from None
    require(isinstance(value, dict), "Expected a JSON object.")
    return value


def _fields(value, names):
    require(isinstance(value, dict) and value.keys() >= set(names.split()), "Required fields are missing.")
    return value


def _uuid(value):
    try:
        identifier = UUID(value)
    except (AttributeError, TypeError, ValueError):
        raise InvalidTelemetry("Invalid UUID.") from None
    require(str(identifier) == value, "Invalid UUID.")
    return identifier


def _int(value, minimum=0, maximum=BIGINT_MAX):
    require(type(value) is int and minimum <= value <= maximum, "Integer telemetry or snapshot field out of range.")
    return value


def _number(value, minimum, maximum):
    require(type(value) in (float, int) and minimum <= value <= maximum, "Numeric field out of range.")


def _text(value):
    require(isinstance(value, str) and bool(value.strip()) and "\0" not in value, "Invalid text field.")


def _utc(value):
    require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value
    ), "Expected an ISO 8601 UTC timestamp.")
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except ValueError:
        raise InvalidTelemetry("Invalid UTC timestamp.") from None


def _position(value):
    _number(value["longitude"], -180, 180)
    _number(value["latitude"], -90, 90)


@dataclass(frozen=True)
class Telemetry:
    message_id: UUID
    run_id: UUID
    entity_type: str
    entity_id: UUID
    sequence: int
    simulated_at: datetime
    payload: dict


def parse_telemetry(routing_key: str, raw: bytes) -> Telemetry:
    payload = _fields(_json_object(raw), "message_id schema_version run_id sequence simulated_at fraction capacity_ml status")
    require(_int(payload["schema_version"], 1, 1) == 1, "Unsupported telemetry schema.")
    parts = routing_key.split(".")
    require(len(parts) == 6 and parts[:2] == ["wasteoptima", "runs"] and parts[-1] == "telemetry"
            and parts[3] in ("containers", "vehicles"), "Invalid telemetry routing key.")
    require(payload["fraction"] in FRACTIONS, "Invalid waste fraction.")
    capacity = _int(payload["capacity_ml"], 1)
    entity_type = parts[3][:-1]
    if entity_type == "container":
        _fields(payload, "container_id run_platform_id volume_ml excess_generated_ml fill_level_pct waste_volume_liters threshold_reached")
        _uuid(payload["run_platform_id"])
        _int(payload["volume_ml"], 0, capacity)
        _int(payload["excess_generated_ml"])
        _number(payload["fill_level_pct"], 0, 100)
        _number(payload["waste_volume_liters"], 0, capacity / 1000)
        require(type(payload["threshold_reached"]) is bool and payload["status"] in CONTAINER_STATES,
                "Invalid container state.")
    else:
        _fields(payload, "vehicle_id longitude latitude load_ml distance_travelled_mm")
        _position(payload)
        _int(payload["load_ml"], 0, capacity)
        _int(payload["distance_travelled_mm"])
        require(payload["status"] in VEHICLE_STATES, "Invalid vehicle state.")
    run_id = _uuid(payload["run_id"])
    entity_id = _uuid(payload[f"{entity_type}_id"])
    require(parts[2] == str(run_id) and parts[4] == str(entity_id), "Routing key does not match telemetry IDs.")
    return Telemetry(_uuid(payload["message_id"]), run_id, entity_type, entity_id, _int(payload["sequence"], 1),
                     _utc(payload["simulated_at"]), payload)


def _snapshot_platforms(rows):
    identifiers = set()
    require(isinstance(rows, list) and rows, "Snapshot requires active platforms.")
    for row in rows:
        _fields(row, "run_platform_id reference_platform_id logical_key label longitude latitude routing_node is_active")
        platform_id = _uuid(row["run_platform_id"])
        require(platform_id not in identifiers and row["is_active"] is True, "Invalid snapshot platform.")
        identifiers.add(platform_id)
        _int(row["reference_platform_id"], 1, 2**31 - 1)
        _text(row["logical_key"])
        require(isinstance(row["label"], str) and "\0" not in row["label"], "Invalid platform label.")
        _position(row)
        _int(row["routing_node"], 1)
    return identifiers


def _snapshot_containers(rows, platform_ids):
    pairs, identifiers = set(), set()
    require(isinstance(rows, list) and rows, "Snapshot requires containers.")
    for row in rows:
        _fields(row, "container_id run_platform_id fraction_code capacity_ml initial_volume_ml volume_ml excess_generated_ml status")
        identifier = _uuid(row["container_id"])
        require(identifier not in identifiers and row["fraction_code"] in FRACTIONS
                and row["status"] in CONTAINER_STATES, "Invalid snapshot container.")
        identifiers.add(identifier)
        pairs.add((_uuid(row["run_platform_id"]), row["fraction_code"]))
        capacity = _int(row["capacity_ml"], 1)
        require(_int(row["initial_volume_ml"], 0, capacity) == _int(row["volume_ml"], 0, capacity),
                "Snapshot container volume is not initial.")
        _int(row["excess_generated_ml"])
    require(len(pairs) == len(rows) and pairs == {(p, f) for p in platform_ids for f in FRACTIONS},
            "Snapshot must have exactly four fractions at each active platform.")


def _snapshot_vehicles(rows):
    identifiers = set()
    require(isinstance(rows, list) and rows, "Snapshot requires vehicles.")
    for row in rows:
        _fields(row, "vehicle_id logical_key fraction_code capacity_ml initial_node longitude latitude initial_load_ml load_ml distance_travelled_mm status")
        identifier = _uuid(row["vehicle_id"])
        require(identifier not in identifiers and row["fraction_code"] in FRACTIONS
                and row["status"] in VEHICLE_STATES, "Invalid snapshot vehicle.")
        identifiers.add(identifier)
        _text(row["logical_key"])
        _position(row)
        _int(row["initial_node"], 1)
        capacity = _int(row["capacity_ml"], 1)
        require(_int(row["initial_load_ml"], 0, capacity) == _int(row["load_ml"], 0, capacity),
                "Snapshot vehicle load is not initial.")
        _int(row["distance_travelled_mm"])


def load_snapshot(directory: Path, run_id: UUID) -> dict:
    path = (directory / f"{run_id}.json").resolve()
    require(path.parent == directory.resolve(), "Snapshot path leaves the configured directory.")
    try:
        document = _json_object(path.read_bytes())
    except FileNotFoundError:
        raise InvalidTelemetry("Unknown run without an initialization snapshot.") from None
    _fields(document, "snapshot_schema_version gis_dataset_id version_label scenario run platforms containers vehicles")
    _int(document["snapshot_schema_version"], 1, 1)
    _uuid(document["gis_dataset_id"])
    _text(document["version_label"])
    scenario = _fields(document["scenario"], "scenario_id name")
    _text(scenario["name"])
    run = _fields(document["run"], "run_id scenario_id strategy seed sim_start_at simulated_at horizon_ms "
                  "telemetry_interval_ms threshold_basis_points config_snapshot algorithm_versions")
    require(_uuid(run["run_id"]) == run_id and _uuid(run["scenario_id"]) == _uuid(scenario["scenario_id"])
            and run["strategy"] in ("traditional", "optimized"), "Snapshot run identity or strategy is invalid.")
    _int(run["seed"], -BIGINT_MAX - 1)
    _int(run["telemetry_interval_ms"], 1, 2**31 - 1)
    _int(run["threshold_basis_points"], 1, 10000)
    horizon = _int(run["horizon_ms"], 1)
    start = _utc(run["sim_start_at"])
    require(start == _utc(run["simulated_at"]), "Snapshot clock is not initial.")
    try:
        start + timedelta(milliseconds=horizon)
    except OverflowError:
        raise InvalidTelemetry("Snapshot horizon exceeds the supported timestamp range.") from None
    config = _fields(run["config_snapshot"], "platform_count vehicle_count")
    require(isinstance(run["algorithm_versions"], dict), "Invalid snapshot algorithm versions.")
    platforms = _snapshot_platforms(document["platforms"])
    _snapshot_containers(document["containers"], platforms)
    _snapshot_vehicles(document["vehicles"])
    require(len(platforms) == _int(config["platform_count"], 1)
            and len(document["vehicles"]) == _int(config["vehicle_count"], 1), "Snapshot entity counts do not match.")
    return document
