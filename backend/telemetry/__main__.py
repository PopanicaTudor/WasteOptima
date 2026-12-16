"""Consume T11 telemetry and persist it using the private runtime profile."""

import argparse
import logging
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue

import psycopg
from dotenv import dotenv_values, load_dotenv
from psycopg.conninfo import conninfo_to_dict

from database.hosted.connection import (
    REVIEWED_CA_SHA256, HostedTarget, TargetError, connect_hosted, read_only_session, require_backend_tls,
)
from database.hosted.policy import verify_runtime
from database.migrate import MigrationError

from .contract import InvalidTelemetry, parse_telemetry
from .store import persist


ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT.parent / "WasteOptima-local"
QUEUE_NAME = "wasteoptima.telemetry"
BINDINGS = tuple(f"wasteoptima.runs.*.{entity}.*.telemetry" for entity in ("containers", "vehicles"))
TIMEOUT = 8
DOCKER_CA = "/run/wasteoptima/tls/prod-ca-2021.crt"


def runtime_target(profile: Path) -> tuple[HostedTarget, str]:
    try:
        settings = dotenv_values(profile, interpolate=False)
        params = conninfo_to_dict(settings["WASTEOPTIMA_RUNTIME_DATABASE_URL"])
        ca_path = Path(settings["WASTEOPTIMA_SUPABASE_CA_FILE"])
        user, project = params["user"].split(".", 1)
        password = params["password"]
        if (set(params) != {"host", "port", "dbname", "user", "password", "sslmode", "sslrootcert", "gssencmode"}
                or not password or user != "wasteoptima_app"
                or params["port"] != "5432" or params["dbname"] != "postgres"
                or params["sslmode"] != "verify-full" or params["sslrootcert"] != DOCKER_CA
                or params["gssencmode"] != "disable" or not ca_path.is_absolute()):
            raise ValueError
        # The URL names the container mount; the worker runs on the host and uses the private CA file.
        return HostedTarget(project, params["host"], 5432, "postgres", user, ca_path, REVIEWED_CA_SHA256), password
    except (KeyError, OSError, TypeError, ValueError, psycopg.Error):
        raise TargetError("The private runtime profile must specify the dedicated login and reviewed TLS settings.") from None


@contextmanager
def broker_connection():
    import pika

    username, password = os.getenv("RABBITMQ_DEFAULT_USER"), os.getenv("RABBITMQ_DEFAULT_PASS")
    if not username or not password:
        raise RuntimeError("RabbitMQ credentials are missing.")
    parameters = pika.ConnectionParameters(
        host=os.getenv("RABBITMQ_HOST", "127.0.0.1"), port=int(os.getenv("RABBITMQ_AMQP_PORT", "5672")),
        credentials=pika.PlainCredentials(username, password), connection_attempts=1,
        socket_timeout=TIMEOUT, stack_timeout=2 * TIMEOUT, blocked_connection_timeout=TIMEOUT, heartbeat=TIMEOUT,
    )
    with pika.Connection(parameters, timeout=2 * TIMEOUT, work_queue_put_timeout=TIMEOUT,
                         shutdown_drain_timeout=TIMEOUT) as connection:
        yield connection


def handle_delivery(channel, method, body: bytes, db, snapshot_dir: Path) -> str:
    try:
        outcome = persist(db, snapshot_dir, parse_telemetry(method.routing_key, body))
    except InvalidTelemetry:
        channel.basic_reject(method.delivery_tag, requeue=False)
        return "rejected"
    channel.basic_ack(method.delivery_tag)
    return outcome


def subscribe(channel):
    channel.queue_declare(queue=QUEUE_NAME, durable=True, timeout=TIMEOUT)
    for binding in BINDINGS:
        channel.queue_bind(exchange="amq.topic", queue=QUEUE_NAME, routing_key=binding, timeout=TIMEOUT)
    channel.basic_qos(prefetch_count=1, timeout=TIMEOUT)
    deliveries = Queue()

    def on_delivery(_channel, method, _properties, body):
        deliveries.put((method, body))

    tag = channel.basic_consume(QUEUE_NAME, on_delivery, auto_ack=False, timeout=TIMEOUT)
    return deliveries, tag


def consume(connection, db, snapshot_dir: Path):
    channel = connection.channel(timeout=TIMEOUT)
    deliveries, tag = subscribe(channel)
    print(f"Consuming {QUEUE_NAME}.", flush=True)
    try:
        while connection.is_open and channel.is_open:
            try:
                method, body = deliveries.get(timeout=1)
            except Empty:
                continue
            if handle_delivery(channel, method, body, db, snapshot_dir) == "rejected":
                print("Rejected invalid telemetry.", file=sys.stderr)
        raise RuntimeError("AMQP connection or channel closed.")
    finally:
        # Any delivery not acknowledged after commit is requeued when the channel closes.
        if channel.is_open:
            try:
                channel.basic_cancel(tag, timeout=TIMEOUT)
            finally:
                channel.close(timeout=TIMEOUT)


def main(argv: list[str] | None = None) -> int:
    import pika

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-profile", type=Path, default=PRIVATE / "deployment" / "runtime.env")
    parser.add_argument("--snapshot-dir", type=Path, default=PRIVATE / "snapshots")
    args = parser.parse_args(argv)
    for library in ("pika", "psycopg", "dotenv"):
        logging.getLogger(library).setLevel(logging.CRITICAL + 1)
    phase = "configuration"
    try:
        snapshot_dir = args.snapshot_dir.resolve()
        if snapshot_dir.is_relative_to(ROOT):
            raise TargetError("Keep initialization snapshots outside the repository.")
        target, password = runtime_target(args.runtime_profile)
        load_dotenv(ROOT / ".env")
        phase = "PostgreSQL connection and contract"
        with connect_hosted(target, "runtime-check", password) as db:
            with db.transaction():
                read_only_session(db)
                require_backend_tls(db)
                verify_runtime(db)
            phase = "AMQP delivery"
            with broker_connection() as connection:
                consume(connection, db, snapshot_dir)
    except KeyboardInterrupt:
        print("Telemetry worker stopped.", file=sys.stderr)
        return 130
    except (TargetError, MigrationError):
        print(f"FAIL ({phase}): Verify the private runtime settings and migration status.", file=sys.stderr)
        return 1
    except (pika.exceptions.AMQPError, psycopg.Error, OSError, ValueError, RuntimeError):
        print(f"FAIL ({phase}): Check the local services and runtime configuration before restarting.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
