from contextlib import contextmanager
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest
from firebase_admin import exceptions
from psycopg.types.json import Jsonb

from backend.app import read_queries
from backend.firebase_sync import projection, publisher
from backend.telemetry import store
from database.test_connection import connect_fixture
from database.tests.test_schema_constraints import insert, make_release, run_values
from database.tests.test_telemetry import decode, generated


def test_projection_has_the_same_snapshot_even_if_telemetry_commits_mid_read(generated):
    simulation, path, batches = generated
    first, next_message = decode(batches[0][0]), decode(batches[0][-1])

    with connect_fixture("wasteoptima_app") as reader, connect_fixture("wasteoptima_app") as writer:
        assert store.persist(writer, path.parent, first) == "applied"

        class DuringRead:
            transaction = reader.transaction
            execute = reader.execute

            @contextmanager
            def cursor(self, **kwargs):
                with reader.cursor(**kwargs) as cursor:
                    original = cursor.execute

                    def execute(query, params):
                        if query == read_queries.CONTAINERS:
                            assert store.persist(writer, path.parent, next_message) == "applied"
                        return original(query, params)

                    yield Mock(execute=execute)

        before = projection.read_run(DuringRead(), simulation.run_id)
        after = projection.read_run(reader, simulation.run_id)

    assert before["state_version"] == "1"
    assert "last_simulated_at" not in before["vehicles"][str(next_message.entity_id)]
    assert after["state_version"] == "2"
    assert after["vehicles"][str(next_message.entity_id)]["last_simulated_at"] == "2026-12-16T00:00:05Z"
    assert after["containers"][str(first.entity_id)]["volume_ml"] == str(first.payload["volume_ml"])
    assert after["live_metrics"]["container_count"] == 4
    assert after["live_metrics"]["vehicle_count"] == 1


def test_completed_run_is_restored_and_history_does_not_increase_its_version(generated, monkeypatch):
    simulation, path, batches = generated
    run_id = simulation.run_id
    messages = [decode(message) for batch in batches for message in batch]
    with connect_fixture("wasteoptima_app") as connection:
        for message in messages:
            assert store.persist(connection, path.parent, message) == "applied"
        assert store.persist(connection, path.parent, messages[0]) == "duplicate"
        publish = Mock()
        monkeypatch.setattr(publisher, "publish_run", publish)
        sync = publisher.Synchronizer(object())
        sync.tick(connection)
        data = publish.call_args.args[2]
        assert data["status"] == "completed" and data["state_version"] == "15"
        assert data["simulated_time"] == "2026-12-16T00:00:12Z"
        sync.tick(connection)
        publish.assert_called_once()


def test_failed_transaction_late_telemetry_and_outage_do_not_publish_uncommitted_state(generated, monkeypatch):
    simulation, path, batches = generated
    run_id = simulation.run_id
    newest, oldest = decode(batches[2][0]), decode(batches[0][0])
    advance = store._advance_run

    def fail(*args):
        advance(*args)
        raise psycopg.OperationalError("fixture failure before commit")

    with connect_fixture("wasteoptima_app") as writer, connect_fixture("wasteoptima_app") as reader:
        monkeypatch.setattr(store, "_advance_run", fail)
        with pytest.raises(psycopg.OperationalError):
            store.persist(writer, path.parent, newest)
        assert projection.read_run(reader, run_id) is None

        monkeypatch.setattr(store, "_advance_run", advance)
        assert store.persist(writer, path.parent, newest) == "applied"
        now = 0
        sync = publisher.Synchronizer(object(), clock=lambda: now)
        publish = Mock(side_effect=[exceptions.UnavailableError("fixture outage"), "published"])
        monkeypatch.setattr(publisher, "publish_run", publish)
        sync.tick(reader)
        assert store.persist(writer, path.parent, oldest) == "historical"
        assert store.persist(writer, path.parent, oldest) == "duplicate"
        now = 1
        sync.tick(reader)
        assert sync.synced == {run_id: 1}
        assert publish.call_args_list[0].args[2] == publish.call_args_list[1].args[2]
        assert publish.call_args.args[2]["containers"][str(newest.entity_id)]["volume_ml"] == str(newest.payload["volume_ml"])


def test_threshold_alert_enters_and_leaves_at_exact_authoritative_volumes(generated):
    simulation, path, batches = generated
    with connect_fixture("wasteoptima_app") as connection:
        for batch, difference in ((batches[0], 0), (batches[1], -1)):
            topic, payload = batch[0]
            capacity = payload["capacity_ml"]
            volume = (capacity * 8000 + 9999) // 10_000 + difference
            message = decode((topic, payload | {
                "volume_ml": volume, "waste_volume_liters": volume / 1000,
                "fill_level_pct": volume * 100 / capacity, "threshold_reached": difference == 0,
            }))
            assert store.persist(connection, path.parent, message) == "applied"
            data = projection.read_run(connection, simulation.run_id)
            container = data["containers"][str(message.entity_id)]
            assert container["volume_ml"] == str(volume) and container["threshold_reached"] == (difference == 0)
            if difference == 0:
                alert = data["active_alerts"][str(message.entity_id)]
                assert alert["threshold_basis_points"] == 8000 and alert["volume_ml"] == str(volume)
                assert data["live_metrics"]["active_alert_count"] == 1
            else:
                assert "active_alerts" not in data and data["live_metrics"]["active_alert_count"] == 0


def test_empty_run_has_zero_metrics_and_no_null_or_empty_children(migrated):
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        dataset = make_release(connection, b"e")
        scenario = uuid4()
        insert(connection, "simulation_scenario", scenario_id=scenario, gis_dataset_id=dataset,
               name="Empty projection fixture", configuration=Jsonb({}))
        run = run_values(dataset, scenario)
        insert(connection, "simulation_run", **run)
    with connect_fixture("wasteoptima_app") as connection:
        data = projection.read_run(connection, run["run_id"])
    assert data["state_version"] == "0"
    assert {"containers", "vehicles", "active_alerts", "ended_at"}.isdisjoint(data)
    assert data["live_metrics"]["container_count"] == data["live_metrics"]["vehicle_count"] == 0
    assert data["live_metrics"]["waste_volume_ml"] == data["live_metrics"]["distance_travelled_mm"] == "0"
