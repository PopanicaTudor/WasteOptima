from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event
from uuid import uuid4

import networkx as nx
import pytest
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row

from backend.app import create_app, read_queries, routes
from backend.routing import store
from backend.routing.roads import PlanningError, load_roads
from backend.telemetry import store as telemetry
from backend.telemetry.contract import Telemetry
from backend.tests.test_routing import artifact, graph
from database.test_connection import connect_fixture
from database.tests.test_schema_constraints import ORIGIN, container, insert, make_release, run_values, vehicle


@pytest.fixture
def planning(migrated, tmp_path):
    path = tmp_path / "roads.graphml"
    source = graph()
    source.add_edge(3, 2, length=8)
    nx.write_graphml(source, path)
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        dataset = make_release(connection, b"r")
        insert(connection, "gis_artifact", gis_dataset_id=dataset, artifact_kind="graph_routable", **artifact(path))
        scenario = uuid4()
        insert(connection, "simulation_scenario", scenario_id=scenario, gis_dataset_id=dataset,
               name="Routing fixture", configuration=Jsonb({}))
        run = run_values(dataset, scenario, status="initialized", initialized_at=ORIGIN, input_fingerprint=bytes(32))
        insert(connection, "simulation_run", **run)
        run_id = run["run_id"]
        containers = []
        for node in (2, 3):
            platform_id = uuid4()
            insert(connection, "run_platform", run_id=run_id, run_platform_id=platform_id, gis_dataset_id=dataset,
                   logical_key=f"test-{node}", longitude=26 + node * 0.001, latitude=44.4, routing_node=node)
            row = container({"run_id": run_id, "platform": platform_id})
            insert(connection, "container", **row)
            containers.append(row["container_id"])
        car = vehicle({"run_id": run_id}, longitude=26.001, latitude=44.4, initial_node=1)
        insert(connection, "vehicle", **car)
    with connect_fixture("wasteoptima_app") as connection:
        release = store.read_release(connection, run_id)
    return run_id, load_roads(path, release), release, containers, car


def test_demo_plans_and_rest_serializes_ordered_stops(planning, monkeypatch):
    run_id, roads, release, containers, car = planning
    with connect_fixture("wasteoptima_app") as connection:
        preview = store.plan_run(connection, run_id, roads, release, demo_containers=containers)
        assert preview["state_version"] == "0" and len(preview["demo_requests"]) == 2
        assert connection.execute("SELECT count(*) FROM wasteoptima.route").fetchone() == (0,)
        result = store.plan_run(connection, run_id, roads, release, apply=True, demo_containers=containers)
        plan = result["routes"][0]
        assert result["state_version"] == "1"
        assert plan["vehicle_id"] == car["vehicle_id"] and plan["reserved_volume_ml"] == "10"
        assert store.plan_run(connection, run_id, roads, release, apply=True, demo_containers=containers)["state_version"] == "1"
        assert connection.execute("SELECT status FROM wasteoptima.collection_request ORDER BY request_id").fetchall() == [
            ("assigned",), ("assigned",),
        ]
        assert connection.execute("SELECT status, load_ml FROM wasteoptima.vehicle").fetchone() == ("idle", 0)
        monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
        app = create_app()
        monkeypatch.setattr(routes, "run_read_status", lambda *_args: 200)

        def fetch(_url, query, params):
            assert query == read_queries.ROUTES
            with connection.cursor(row_factory=dict_row, binary=True) as cursor:
                return cursor.execute(query, params).fetchall()

        monkeypatch.setattr(routes, "fetch_rows", fetch)
        response = app.test_client().get(f"/api/v1/runs/{run_id}/routes")
        assert response.status_code == 200
        (route,) = response.json["data"]
        assert route["geometry"]["type"] == "LineString"
        assert route["planned_distance_m"] == plan["planned_distance_m"]
        assert_route_stops(route["stops"], plan, containers)


def assert_route_stops(stops, plan, containers):
    assert [stop["stop_no"] for stop in stops] == [1, 2]
    assert [stop["request_id"] for stop in stops] == list(map(str, plan["requests"]))
    assert {stop["container_id"] for stop in stops} == set(map(str, containers))
    assert {stop["routing_node"] for stop in stops} == {"2", "3"}
    assert all(stop["planned_sim_at"] is None and stop["status"] == "planned" for stop in stops)


def test_failed_planning_is_atomic_and_completed_run_is_dry_run_only(planning, monkeypatch):
    run_id, roads, release, containers, _ = planning
    save = store._save_route

    def fail(*args):
        save(*args)
        raise PlanningError("fixture rollback")

    with connect_fixture("wasteoptima_app") as connection:
        monkeypatch.setattr(store, "_save_route", fail)
        with pytest.raises(PlanningError, match="fixture rollback"):
            store.plan_run(connection, run_id, roads, release, apply=True, demo_containers=containers)
        for table in ("collection_request", "route_stop", "route"):
            assert connection.execute(f"SELECT count(*) FROM wasteoptima.{table}").fetchone() == (0,)
        assert connection.execute("SELECT state_version FROM wasteoptima.simulation_run").fetchone() == (0,)
    with connect_fixture("wasteoptima_app") as connection:
        connection.execute(
            """UPDATE wasteoptima.simulation_run SET status = 'completed', ended_at = sim_start_at,
               simulated_at = sim_start_at + interval '5 seconds'"""
        )
        assert store.plan_run(connection, run_id, roads, release, demo_containers=containers)["routes"]
        with pytest.raises(PlanningError, match="initialized"):
            store.plan_run(connection, run_id, roads, release, apply=True, demo_containers=containers)


def test_planner_reads_capacity_after_concurrent_telemetry_commits(planning, monkeypatch, tmp_path):
    run_id, roads, release, containers, car = planning
    advanced, planner_waiting, finish = Event(), Event(), Event()
    original_advance, original_lock = telemetry._advance_run, store.lock_run
    payload = {"fraction": car["fraction_code"], "capacity_ml": car["capacity_ml"],
               "load_ml": car["capacity_ml"], "longitude": car["longitude"], "latitude": car["latitude"],
               "distance_travelled_mm": 0, "status": "idle"}
    message = Telemetry(uuid4(), run_id, "vehicle", car["vehicle_id"], 1,
                        datetime.fromisoformat("2026-01-01T00:00:05+00:00"), payload)

    def hold(*args):
        original_advance(*args)
        advanced.set()
        assert finish.wait(5)

    def wait_on_lock(*args):
        planner_waiting.set()
        return original_lock(*args)

    monkeypatch.setattr(telemetry, "_advance_run", hold)
    monkeypatch.setattr(store, "lock_run", wait_on_lock)

    def persist():
        with connect_fixture("wasteoptima_app") as db:
            return telemetry.persist(db, tmp_path, message)

    def plan():
        with connect_fixture("wasteoptima_app") as db:
            return store.plan_run(db, run_id, roads, release, apply=True, demo_containers=containers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(persist)
        try:
            assert advanced.wait(5)
            planner = pool.submit(plan)
            assert planner_waiting.wait(5)
            assert not planner.done()
        finally:
            finish.set()
        assert writer.result(timeout=8) == "applied"
        result = planner.result(timeout=8)
    assert result["state_version"] == "2" and not result["routes"]
    assert {item["reason"] for item in result["unassigned"]} == {"insufficient_capacity"}
