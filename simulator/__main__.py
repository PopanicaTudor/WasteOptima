"""Publish a standalone WasteOptima run to the local MQTT broker."""

import argparse
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from time import monotonic, sleep
from urllib.request import urlopen

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

from .simulation import (
    DEFAULT_CAPACITIES_ML, DEFAULT_RATES_ML_PER_SECOND, FRACTIONS,
    Simulation, SimulationConfig, SimulationError, write_snapshot,
)


REPOSITORY = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 8


def fraction_value(value: str) -> tuple[str, int]:
    fraction, separator, amount = value.partition("=")
    if fraction not in FRACTIONS or not separator:
        raise argparse.ArgumentTypeError("Use FRACTION=INTEGER with one of the four fraction codes.")
    try:
        return fraction, int(amount)
    except ValueError:
        raise argparse.ArgumentTypeError("The fraction value must be an integer.") from None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platforms", type=int, default=62, help="Active platforms (use 10 for the demo).")
    parser.add_argument("--vehicles", type=int, default=5)
    parser.add_argument("--interval-seconds", type=int, default=5)
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--duration-seconds", type=int, default=60)
    duration.add_argument("--smoke", action="store_true", help="Publish exactly three telemetry cycles.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threshold-pct", type=int, default=80)
    parser.add_argument("--vehicle-capacity-ml", type=int, default=8_000_000)
    parser.add_argument("--capacity-ml", type=fraction_value, action="append", default=[], metavar="FRACTION=ML")
    parser.add_argument("--rate-ml-per-second", type=fraction_value, action="append", default=[], metavar="FRACTION=ML")
    parser.add_argument("--api-base", default="http://127.0.0.1:5000/api/v1")
    parser.add_argument("--snapshot-dir", type=Path, default=REPOSITORY.parent / "WasteOptima-local" / "snapshots")
    return parser.parse_args(argv)


def fetch_platforms(api_base: str) -> list[dict]:
    with urlopen(f"{api_base.rstrip('/')}/gis/platforms", timeout=TIMEOUT_SECONDS) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise SimulationError("The GIS API must return a data array.")
    return payload["data"]


@contextmanager
def mqtt_session(run_id: str):
    username = os.environ.get("RABBITMQ_DEFAULT_USER")
    password = os.environ.get("RABBITMQ_DEFAULT_PASS")
    if not username or not password:
        raise SimulationError("Set RABBITMQ_DEFAULT_USER and RABBITMQ_DEFAULT_PASS.")
    host = os.getenv("RABBITMQ_HOST", "127.0.0.1")
    port = int(os.getenv("RABBITMQ_MQTT_PORT", "1883"))
    if not 1 <= port <= 65535:
        raise SimulationError("Set a valid RABBITMQ_MQTT_PORT.")
    result = Queue()
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"wasteoptima-{run_id}",
        clean_session=True,
        protocol=mqtt.MQTTv311,
        reconnect_on_failure=False,
    )
    client.username_pw_set(username, password)
    client.connect_timeout = TIMEOUT_SECONDS

    def on_connect(_client, _userdata, _flags, reason_code, _properties):
        result.put(reason_code)

    client.on_connect = on_connect
    try:
        if client.connect(host, port) != mqtt.MQTT_ERR_SUCCESS or client.loop_start() != mqtt.MQTT_ERR_SUCCESS:
            raise SimulationError("Could not start the MQTT connection.")
        try:
            reason_code = result.get(timeout=TIMEOUT_SECONDS)
        except Empty:
            raise SimulationError("Timed out waiting for MQTT connection confirmation.") from None
        if reason_code.is_failure:
            raise SimulationError("The broker rejected the MQTT connection.")
        yield client
    finally:
        try:
            client.disconnect()
        finally:
            client.loop_stop()


def publish_cycle(client: mqtt.Client, messages: list[tuple[str, dict]]):
    if not client.is_connected():
        raise SimulationError("The MQTT connection was lost.")
    pending = []
    deadline = monotonic() + TIMEOUT_SECONDS
    for topic, message in messages:
        publication = client.publish(topic, json.dumps(message, allow_nan=False), qos=1, retain=False)
        if publication.rc != mqtt.MQTT_ERR_SUCCESS:
            raise SimulationError("The MQTT client could not queue telemetry.")
        pending.append(publication)
    for publication in pending:
        publication.wait_for_publish(timeout=max(0.0, deadline - monotonic()))
        if not publication.is_published():
            raise SimulationError("Timed out waiting for MQTT publication confirmation.")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    phase = "configuration"
    try:
        load_dotenv(REPOSITORY / ".env")
        config = SimulationConfig(
            platform_count=args.platforms,
            vehicle_count=args.vehicles,
            interval_seconds=args.interval_seconds,
            duration_seconds=3 * args.interval_seconds if args.smoke else args.duration_seconds,
            seed=args.seed,
            threshold_pct=args.threshold_pct,
            vehicle_capacity_ml=args.vehicle_capacity_ml,
            capacities_ml=DEFAULT_CAPACITIES_ML | dict(args.capacity_ml),
            rates_ml_per_second=DEFAULT_RATES_ML_PER_SECOND | dict(args.rate_ml_per_second),
        )
        snapshot_dir = args.snapshot_dir.resolve()
        if snapshot_dir.is_relative_to(REPOSITORY):
            raise SimulationError("Write simulation snapshots outside the repository.")
        phase = "GIS initialization"
        simulation = Simulation(config, fetch_platforms(args.api_base))
        phase = "MQTT connection"
        with mqtt_session(str(simulation.run_id)) as client:
            phase = "snapshot"
            snapshot = write_snapshot(simulation, snapshot_dir, REPOSITORY)
            print(f"Run {simulation.run_id}. Initialization snapshot: {snapshot}", flush=True)
            phase = "MQTT publication"
            start = monotonic()
            while simulation.elapsed_seconds < config.duration_seconds:
                tick = min(simulation.elapsed_seconds + config.interval_seconds, config.duration_seconds)
                sleep(max(0.0, start + tick - monotonic()))
                messages = simulation.next_cycle()
                publish_cycle(client, messages)
                print(f"Cycle {simulation.sequence}: {len(messages)} messages acknowledged.", flush=True)
    except KeyboardInterrupt:
        print("Simulation stopped.", file=sys.stderr)
        return 130
    except SimulationError as error:
        print(f"FAIL ({phase}): {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, OverflowError):
        print(f"FAIL ({phase}): Check the simulator settings and local services.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
