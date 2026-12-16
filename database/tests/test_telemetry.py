import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import psycopg
import pytest

from backend.telemetry import store
from backend.telemetry.__main__ import handle_delivery, runtime_target
from backend.telemetry.contract import InvalidTelemetry, parse_telemetry
from database.hosted.connection import TargetError
from database.test_connection import connect_fixture
from database.tests.test_schema_constraints import make_platform, make_release
from simulator.simulation import Simulation, SimulationConfig, write_snapshot


@pytest.fixture
def generated(migrated, tmp_path):
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        dataset = make_release(connection, b"t")
        make_platform(connection, dataset)
    rows = [{
        "gis_dataset_id": str(dataset), "version_label": str(dataset), "source_platform_id": 1,
        "name": "Synthetic", "longitude": 26.0, "latitude": 44.4,
        "nearest_node_in_scc": True, "routing_node": "9000000000",
    }]
    simulation = Simulation(SimulationConfig(platform_count=1, vehicle_count=1, duration_seconds=12), rows,
                            start_at=datetime(2026, 12, 16, tzinfo=timezone.utc))
    path = write_snapshot(simulation, tmp_path, tmp_path / "repo")
    return simulation, path, [simulation.next_cycle() for _ in range(3)]


def delivery(topic, tag=1):
    return SimpleNamespace(routing_key=topic.replace("/", "."), delivery_tag=tag)


def decode(item):
    topic, payload = item
    return parse_telemetry(topic.replace("/", "."), json.dumps(payload).encode())


def counts():
    with connect_fixture("postgres") as connection:
        return connection.execute(
            """SELECT (SELECT count(*) FROM wasteoptima.simulation_scenario),
                      (SELECT count(*) FROM wasteoptima.simulation_run),
                      (SELECT count(*) FROM wasteoptima.run_platform),
                      (SELECT count(*) FROM wasteoptima.container),
                      (SELECT count(*) FROM wasteoptima.vehicle),
                      (SELECT count(*) FROM wasteoptima.telemetry)"""
        ).fetchone()


def test_initialize_once_and_preserve_ids_and_initial_state(generated):
    simulation, path, batches = generated
    first = decode(batches[0][0])
    with connect_fixture("wasteoptima_app") as db:
        assert store.persist(db, path.parent, first) == "applied"
        path.unlink()
        assert store.persist(db, path.parent, first) == "duplicate"
        assert db.execute("SELECT run_id, scenario_id, gis_dataset_id FROM wasteoptima.simulation_run").fetchone() == (
            simulation.run_id, UUID(simulation.initial_snapshot()["scenario"]["scenario_id"]), UUID(simulation.gis_dataset_id),
        )
        assert db.execute("SELECT run_platform_id, reference_platform_id FROM wasteoptima.run_platform").fetchall() == [
            (UUID(simulation.platforms[0].run_platform_id), 1),
        ]
        states = dict((str(identifier), (initial, volume, sequence)) for identifier, initial, volume, sequence in
                      db.execute("SELECT container_id, initial_volume_ml, volume_ml, last_sequence FROM wasteoptima.container"))
        for container in simulation.containers:
            is_first = container.container_id == str(first.entity_id)
            assert states[container.container_id] == (container.initial_volume_ml,
                first.payload["volume_ml"] if is_first else container.initial_volume_ml, 1 if is_first else None)
    assert counts() == (1, 1, 1, 4, 1, 1)


def test_finish_only_when_every_entity_reaches_the_horizon(generated):
    simulation, path, batches = generated
    messages = [decode(message) for batch in batches for message in batch]
    with connect_fixture("wasteoptima_app") as db:
        for message in messages[:-1]:
            assert store.persist(db, path.parent, message) == "applied"
        assert db.execute("SELECT status, simulated_at, state_version FROM wasteoptima.simulation_run").fetchone() == (
            "running", messages[-1].simulated_at, 14,
        )
        assert store.persist(db, path.parent, messages[-1]) == "applied"
        assert db.execute("SELECT status, ended_at IS NOT NULL, state_version FROM wasteoptima.simulation_run").fetchone() == (
            "completed", True, 15,
        )
        actual = db.execute(
            """SELECT vehicle_id, last_sequence, last_simulated_at, longitude, latitude, load_ml, status
               FROM wasteoptima.vehicle"""
        ).fetchone()
        vehicle = simulation.vehicles[0]
        assert actual == (UUID(vehicle.vehicle_id), 3, messages[-1].simulated_at,
                          vehicle.longitude, vehicle.latitude, vehicle.load_ml, "idle")
    assert counts() == (1, 1, 1, 4, 1, 15)


def test_out_of_order_history_cannot_advance_state_and_conflicts_are_invalid(generated):
    _, path, batches = generated
    newest, oldest = decode(batches[2][0]), decode(batches[0][0])
    with connect_fixture("wasteoptima_app") as db:
        assert store.persist(db, path.parent, newest) == "applied"
        assert store.persist(db, path.parent, oldest) == "historical"
        assert store.persist(db, path.parent, oldest) == "duplicate"
        topic, payload = batches[0][0]
        for conflicting in (payload | {"message_id": str(uuid4())}, payload | {"status": "out_of_service"}):
            with pytest.raises(InvalidTelemetry, match="Conflicting"):
                store.persist(db, path.parent, decode((topic, conflicting)))
        assert db.execute(
            """SELECT volume_ml, last_sequence, last_simulated_at FROM wasteoptima.container WHERE container_id = %s""",
            (newest.entity_id,),
        ).fetchone() == (newest.payload["volume_ml"], 3, newest.simulated_at)
        assert db.execute("SELECT state_version, simulated_at FROM wasteoptima.simulation_run").fetchone() == (
            1, newest.simulated_at,
        )
    assert counts()[-1] == 2


@pytest.mark.parametrize("change", ["route", "fraction", "capacity", "volume", "timestamp", "entity", "missing_snapshot", "bad_snapshot"])
def test_invalid_delivery_is_rejected_without_committing_state(generated, change):
    _, path, batches = generated
    topic, payload = batches[0][0]
    if change == "route":
        topic = topic.replace(payload["run_id"], str(uuid4()))
    elif change == "fraction":
        payload = payload | {"fraction": "RESIDUAL"}
    elif change == "capacity":
        payload = payload | {"capacity_ml": payload["capacity_ml"] + 1}
    elif change == "volume":
        payload = payload | {"volume_ml": True}
    elif change == "timestamp":
        payload = payload | {"simulated_at": "2026-12-16T00:00:06Z"}
    elif change == "entity":
        replacement = str(uuid4())
        topic = topic.replace(payload["container_id"], replacement)
        payload = payload | {"container_id": replacement}
    elif change == "missing_snapshot":
        path.unlink()
    else:
        path.write_text('{"run":', encoding="utf-8")
    channel = Mock()
    with connect_fixture("wasteoptima_app") as db:
        assert handle_delivery(channel, delivery(topic), json.dumps(payload).encode(), db, path.parent) == "rejected"
    channel.basic_reject.assert_called_once_with(1, requeue=False)
    channel.basic_ack.assert_not_called()
    assert counts() == (0,) * 6


def test_failed_transaction_leaves_delivery_unsettled_and_success_acks_after_commit(generated, monkeypatch):
    _, path, batches = generated
    topic, payload = batches[0][0]
    body = json.dumps(payload).encode()
    channel = Mock()
    advance = store._advance_run

    def fail_after_update(*args):
        advance(*args)
        raise psycopg.OperationalError("Synthetic failure before commit.")

    with connect_fixture("wasteoptima_app") as db:
        monkeypatch.setattr(store, "_advance_run", fail_after_update)
        with pytest.raises(psycopg.OperationalError, match="before commit"):
            handle_delivery(channel, delivery(topic), body, db, path.parent)
        assert counts() == (0,) * 6
        channel.basic_ack.assert_not_called()
        channel.basic_reject.assert_not_called()
        monkeypatch.setattr(store, "_advance_run", advance)

        def verify_commit(_tag):
            assert counts() == (1, 1, 1, 4, 1, 1)

        channel.basic_ack.side_effect = verify_commit
        assert handle_delivery(channel, delivery(topic, tag=2), body, db, path.parent) == "applied"
        assert handle_delivery(channel, delivery(topic, tag=3), body, db, path.parent) == "duplicate"
    assert channel.basic_ack.call_args_list == [((2,), {}), ((3,), {})]
    channel.basic_reject.assert_not_called()


def test_concurrent_first_messages_initialize_one_run(generated):
    _, path, batches = generated

    def process(item):
        with connect_fixture("wasteoptima_app") as db:
            return store.persist(db, path.parent, decode(item))

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(process, (batches[0][0], batches[0][-1])))
    assert outcomes == ["applied", "applied"]
    assert counts() == (1, 1, 1, 4, 1, 2)


def test_runtime_profile_translates_ca_and_refuses_elevated_login(tmp_path):
    profile, ca = tmp_path / "runtime.env", tmp_path / "test-ca.crt"
    url = ("postgresql://wasteoptima_app.aaaaaaaaaaaaaaaaaaaa:synthetic%40value@aws-0-eu-central-1.pooler.supabase.com"
           ":5432/postgres?sslmode=verify-full&sslrootcert=/run/wasteoptima/tls/prod-ca-2021.crt&gssencmode=disable")
    contents = f"WASTEOPTIMA_RUNTIME_DATABASE_URL={url}\nWASTEOPTIMA_SUPABASE_CA_FILE='{ca}'\n"
    profile.write_text(contents, encoding="utf-8")
    target, password = runtime_target(profile)
    assert target.login == "wasteoptima_app" and target.ca_file == ca
    assert password == "synthetic@value"
    for changed in (contents.replace("wasteoptima_app.", "postgres."), contents.replace("verify-full", "require")):
        profile.write_text(changed, encoding="utf-8")
        with pytest.raises(TargetError, match="private runtime profile"):
            runtime_target(profile)
