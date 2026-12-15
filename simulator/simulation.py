"""Simulation state and the versioned T11 telemetry and snapshot formats."""

import json
import random
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4, uuid5


FRACTIONS = ("PLASTIC_METAL", "PAPER_CARDBOARD", "BIODEGRADABLE", "RESIDUAL")
DEFAULT_CAPACITIES_ML = dict(zip(FRACTIONS, (1_100_000, 1_100_000, 660_000, 1_100_000), strict=True))
DEFAULT_RATES_ML_PER_SECOND = dict(zip(FRACTIONS, (650, 450, 900, 1_100), strict=True))
BIGINT_MAX = 2**63 - 1


class SimulationError(ValueError):
    """A validation or execution failure safe to display."""


@dataclass(frozen=True)
class SimulationConfig:
    platform_count: int = 62
    vehicle_count: int = 5
    interval_seconds: int = 5
    duration_seconds: int = 60
    seed: int = 42
    threshold_pct: int = 80
    vehicle_capacity_ml: int = 8_000_000
    capacities_ml: dict[str, int] = field(default_factory=DEFAULT_CAPACITIES_ML.copy)
    rates_ml_per_second: dict[str, int] = field(default_factory=DEFAULT_RATES_ML_PER_SECOND.copy)

    def __post_init__(self):
        if min(self.platform_count, self.vehicle_count, self.interval_seconds, self.duration_seconds) < 1:
            raise SimulationError("Platform count, vehicle count, interval and duration must be positive.")
        if not 1 <= self.threshold_pct <= 100:
            raise SimulationError("The fill threshold must be between 1 and 100 percent.")
        if not -BIGINT_MAX - 1 <= self.seed <= BIGINT_MAX:
            raise SimulationError("The seed must be a signed 64-bit integer.")
        if not 1 <= self.vehicle_capacity_ml <= BIGINT_MAX:
            raise SimulationError("Vehicle capacity must be positive and fit a PostgreSQL bigint.")
        if self.interval_seconds * 1000 > 2**31 - 1 or self.duration_seconds * 1000 > BIGINT_MAX:
            raise SimulationError("Interval or duration exceeds the PostgreSQL timing fields.")
        if self.capacities_ml.keys() != set(FRACTIONS) or self.rates_ml_per_second.keys() != set(FRACTIONS):
            raise SimulationError("Capacity and generation configuration must cover the four fractions.")
        if any(not 1 <= capacity <= BIGINT_MAX for capacity in self.capacities_ml.values()):
            raise SimulationError("Container capacities must be positive and fit a PostgreSQL bigint.")
        if any(rate < 0 or rate * self.duration_seconds * 5 // 4 > BIGINT_MAX
               for rate in self.rates_ml_per_second.values()):
            raise SimulationError("Generation rates must be nonnegative and fit PostgreSQL volumes over the run.")


@dataclass(frozen=True)
class Platform:
    reference_platform_id: int
    label: str
    longitude: float
    latitude: float
    routing_node: int
    run_platform_id: str
    logical_key: str
    is_active: bool = True


@dataclass
class Container:
    container_id: str
    run_platform_id: str
    fraction_code: str
    capacity_ml: int
    initial_volume_ml: int
    volume_ml: int
    excess_generated_ml: int = 0
    status: str = "available"

    def add_waste(self, generated_ml: int):
        accepted = min(generated_ml, self.capacity_ml - self.volume_ml)
        self.volume_ml += accepted
        self.excess_generated_ml += generated_ml - accepted


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: str
    logical_key: str
    fraction_code: str
    capacity_ml: int
    initial_node: int
    longitude: float
    latitude: float
    initial_load_ml: int = 0
    load_ml: int = 0
    distance_travelled_mm: int = 0
    status: str = "idle"


def _read_platforms(rows: list[dict], run_id: UUID) -> tuple[str, str, list[Platform]]:
    if not rows:
        raise SimulationError("The GIS API returned no collection platforms.")
    platforms = []
    seen = set()
    try:
        gis_id = str(UUID(rows[0]["gis_dataset_id"]))
        version_label = rows[0]["version_label"]
        if not isinstance(version_label, str) or not version_label.strip():
            raise ValueError
        for row in rows:
            if str(UUID(row["gis_dataset_id"])) != gis_id or row["version_label"] != version_label:
                raise SimulationError("The GIS API returned a mixture of releases.")
            reference = row["source_platform_id"]
            if type(reference) is not int or not 1 <= reference <= 2**31 - 1 or reference in seen:
                raise ValueError
            seen.add(reference)
            nearest_in_scc = row["nearest_node_in_scc"]
            if type(nearest_in_scc) is not bool:
                raise ValueError
            if not nearest_in_scc:
                continue
            node = row["routing_node"]
            longitude, latitude, label = row["longitude"], row["latitude"], row["name"]
            if node is None:
                continue
            if (not (type(node) is int or (type(node) is str and node.isascii() and node.isdecimal()))
                    or not 1 <= int(node) <= BIGINT_MAX
                    or type(longitude) not in (int, float) or not -180 <= longitude <= 180
                    or type(latitude) not in (int, float) or not -90 <= latitude <= 90
                    or not isinstance(label, str)):
                raise ValueError
            key = f"platform-{reference}"
            platforms.append(Platform(reference, label, longitude, latitude, int(node), str(uuid5(run_id, key)), key))
    except SimulationError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError):
        raise SimulationError("The GIS API returned invalid platform data.") from None
    return gis_id, version_label, sorted(platforms, key=lambda platform: platform.reference_platform_id)


def _utc(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


class Simulation:
    def __init__(
        self, config: SimulationConfig, rows: list[dict], *, run_id: UUID | None = None, start_at: datetime | None = None
    ):
        self.config = config
        self.run_id = run_id or uuid4()
        self.start_at = (start_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        remaining_time = datetime.max.replace(tzinfo=timezone.utc) - self.start_at
        if config.duration_seconds > remaining_time // timedelta(seconds=1):
            raise SimulationError("The simulation end time exceeds the supported timestamp range.")
        self.elapsed_seconds = 0
        self.sequence = 0
        self._random = random.Random(config.seed)
        self.gis_dataset_id, self.version_label, candidates = _read_platforms(rows, self.run_id)
        if len(candidates) < config.platform_count:
            raise SimulationError(
                f"The GIS release has {len(candidates)} eligible platforms, but {config.platform_count} were requested."
            )
        self.platforms = sorted(
            self._random.sample(candidates, config.platform_count), key=lambda platform: platform.reference_platform_id
        )
        self.containers = []
        for platform in self.platforms:
            for fraction in FRACTIONS:
                capacity = config.capacities_ml[fraction]
                volume = capacity * self._random.randint(30, 79) // 100
                entity_id = uuid5(self.run_id, f"{platform.logical_key}:{fraction}")
                self.containers.append(Container(str(entity_id), platform.run_platform_id, fraction, capacity, volume, volume))
        self.vehicles = []
        for index in range(config.vehicle_count):
            platform = self.platforms[index % len(self.platforms)]
            key = f"vehicle-{index + 1}"
            self.vehicles.append(Vehicle(
                str(uuid5(self.run_id, key)), key, FRACTIONS[index % len(FRACTIONS)], config.vehicle_capacity_ml,
                platform.routing_node, platform.longitude, platform.latitude,
            ))

    def initial_snapshot(self) -> dict:
        scenario_id = str(uuid5(self.run_id, "scenario"))
        start = _utc(self.start_at)
        return {
            "snapshot_schema_version": 1,
            "gis_dataset_id": self.gis_dataset_id,
            "version_label": self.version_label,
            "scenario": {"scenario_id": scenario_id, "name": "T11 MQTT simulation"},
            "run": {
                "run_id": str(self.run_id),
                "scenario_id": scenario_id,
                "strategy": "traditional",
                "seed": self.config.seed,
                "sim_start_at": start,
                "simulated_at": start,
                "horizon_ms": self.config.duration_seconds * 1000,
                "telemetry_interval_ms": self.config.interval_seconds * 1000,
                "threshold_basis_points": self.config.threshold_pct * 100,
                "config_snapshot": asdict(self.config),
                "algorithm_versions": {"waste_generation": "uniform-per-second-v1"},
            },
            "platforms": [asdict(platform) for platform in self.platforms],
            "containers": [asdict(container) | {"volume_ml": container.initial_volume_ml, "excess_generated_ml": 0}
                           for container in self.containers],
            "vehicles": [asdict(vehicle) for vehicle in self.vehicles],
        }

    def next_cycle(self) -> list[tuple[str, dict]]:
        seconds = min(self.config.interval_seconds, self.config.duration_seconds - self.elapsed_seconds)
        if seconds == 0:
            return []
        self.elapsed_seconds += seconds
        self.sequence += 1
        messages = []
        for container in self.containers:
            expected = self.config.rates_ml_per_second[container.fraction_code] * seconds
            jitter = expected // 4
            container.add_waste(self._random.randint(expected - jitter, expected + jitter))
            messages.append(self._message("containers", "container_id", container.container_id, container.fraction_code, {
                "run_platform_id": container.run_platform_id,
                "capacity_ml": container.capacity_ml,
                "volume_ml": container.volume_ml,
                "excess_generated_ml": container.excess_generated_ml,
                "fill_level_pct": round(100 * container.volume_ml / container.capacity_ml, 6),
                "waste_volume_liters": container.volume_ml / 1000,
                "threshold_reached": container.volume_ml * 100 >= container.capacity_ml * self.config.threshold_pct,
                "status": container.status,
            }))
        for vehicle in self.vehicles:
            messages.append(self._message("vehicles", "vehicle_id", vehicle.vehicle_id, vehicle.fraction_code, {
                "longitude": vehicle.longitude,
                "latitude": vehicle.latitude,
                "capacity_ml": vehicle.capacity_ml,
                "load_ml": vehicle.load_ml,
                "distance_travelled_mm": vehicle.distance_travelled_mm,
                "status": vehicle.status,
            }))
        return messages

    def _message(self, entity: str, id_field: str, identifier: str, fraction: str, state: dict) -> tuple[str, dict]:
        topic = f"wasteoptima/runs/{self.run_id}/{entity}/{identifier}/telemetry"
        return topic, {
            "message_id": str(uuid5(self.run_id, f"{entity}:{identifier}:{self.sequence}")),
            "schema_version": 1,
            "run_id": str(self.run_id),
            id_field: identifier,
            "sequence": self.sequence,
            "simulated_at": _utc(self.start_at + timedelta(seconds=self.elapsed_seconds)),
            "fraction": fraction,
            **state,
        }


def write_snapshot(simulation: Simulation, directory: Path, repository: Path) -> Path:
    directory = directory.resolve()
    if directory.is_relative_to(repository.resolve()):
        raise SimulationError("Write simulation snapshots outside the repository.")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{simulation.run_id}.json"
    content = json.dumps(simulation.initial_snapshot(), indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as file:
        file.write(content)
    return path
