from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from database.test_connection import connect_fixture

PLASTIC = "PLASTIC_METAL"
RESIDUAL = "RESIDUAL"
ORIGIN = "2026-01-01T00:00:00Z"
LATER = "2026-01-01T00:00:05Z"
POINT = {"longitude": 26.0, "latitude": 44.4}
GEOMETRY = Jsonb({"type": "LineString", "coordinates": [[26.0, 44.4], [26.01, 44.41]]})


def insert(db, table, **values):
    statement = sql.SQL("INSERT INTO wasteoptima.{} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, values)),
        sql.SQL(", ").join(sql.Placeholder() for _ in values),
    )
    db.execute(statement, tuple(values.values()))


def rejects(db, kind, table, **values):
    with pytest.raises(kind), db.transaction():
        insert(db, table, **values)


def make_release(db, fingerprint):
    dataset = uuid4()
    insert(db, "gis_dataset_version", gis_dataset_id=dataset, version_label=str(dataset),
           manifest_version=1, fingerprint=fingerprint * 32, source_metadata=Jsonb({}))
    return dataset


def make_platform(db, dataset, number=1, **overrides):
    values = dict(gis_dataset_id=dataset, source_platform_id=number, name="Synthetic",
                  nearest_node=9_000_000_000, routing_node=9_000_000_000, nearest_node_in_scc=True,
                  road_distance_m=0, routable_road_distance_m=1, routing_node_distance_m=2, **POINT)
    insert(db, "collection_platform", **(values | overrides))


def cell(dataset, **overrides):
    return dict(gis_dataset_id=dataset, population_cell_id=1, source_row=0, source_col=0,
                estimated_population="1.25", **POINT) | overrides


def run_values(dataset, scenario, **overrides):
    return dict(run_id=uuid4(), gis_dataset_id=dataset, scenario_id=scenario,
                strategy="traditional", seed=-7, sim_start_at=ORIGIN, simulated_at=ORIGIN,
                horizon_ms=5000, config_snapshot=Jsonb({}), algorithm_versions=Jsonb({}),
                created_at=ORIGIN) | overrides


def seed_reference_and_runs(db):
    dataset = make_release(db, b"a")
    other_dataset = make_release(db, b"b")
    make_platform(db, dataset)
    make_platform(db, other_dataset)
    make_platform(db, other_dataset, number=2)
    insert(db, "population_cell", **cell(dataset, baseline_platform_id=1, baseline_distance_m=0))
    insert(db, "population_cell", **cell(other_dataset))
    insert(db, "population_cell", **cell(other_dataset, population_cell_id=2, source_col=1))
    scenario, other_scenario = uuid4(), uuid4()
    for scenario_id, gis_dataset_id in ((scenario, dataset), (other_scenario, other_dataset)):
        insert(db, "simulation_scenario", scenario_id=scenario_id, gis_dataset_id=gis_dataset_id,
               name="Synthetic scenario", configuration=Jsonb({}))
    run = run_values(dataset, scenario)
    other_run = run_values(other_dataset, other_scenario)
    insert(db, "simulation_run", **run)
    insert(db, "simulation_run", **other_run)
    platform, inactive, foreign_platform = uuid4(), uuid4(), uuid4()
    for reference, run_id, platform_id, dataset_id, active in (
        (1, run["run_id"], platform, dataset, True),
        (None, run["run_id"], inactive, dataset, False),
        (None, other_run["run_id"], foreign_platform, other_dataset, True),
    ):
        insert(db, "run_platform", run_id=run_id, run_platform_id=platform_id,
               gis_dataset_id=dataset_id, reference_platform_id=reference,
               logical_key=str(platform_id), is_active=active, **POINT)
    return {
        "dataset": dataset, "other_dataset": other_dataset, "scenario": scenario,
        "run_id": run["run_id"], "other_run_id": other_run["run_id"], "platform": platform,
        "inactive": inactive, "foreign_platform": foreign_platform,
    }


@pytest.fixture
def model(owner):
    return seed_reference_and_runs(owner)


def container(model, **overrides):
    return dict(run_id=model["run_id"], container_id=uuid4(), run_platform_id=model["platform"],
                fraction_code=PLASTIC, capacity_ml=10, initial_volume_ml=0, volume_ml=5) | overrides


def vehicle(model, **overrides):
    vehicle_id = uuid4()
    return dict(run_id=model["run_id"], vehicle_id=vehicle_id, logical_key=str(vehicle_id),
                fraction_code=PLASTIC, capacity_ml=20, initial_load_ml=0, load_ml=0,
                initial_node=9_000_000_000, **POINT) | overrides


def assignment(model, **overrides):
    return dict(run_id=model["run_id"], population_cell_id=1, gis_dataset_id=model["dataset"],
                run_platform_id=model["platform"], distance_m=1) | overrides


def test_dataset_scopes_and_optional_platform_reference(owner, model):
    counts = owner.execute(
        """SELECT (SELECT count(*) FROM wasteoptima.population_cell WHERE population_cell_id = 1),
                  (SELECT count(*) FROM wasteoptima.collection_platform WHERE source_platform_id = 1)"""
    ).fetchone()
    assert counts == (2, 2)
    rejects(owner, psycopg.errors.UniqueViolation, "population_cell",
            **cell(model["dataset"], population_cell_id=2))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "population_cell",
            **cell(model["dataset"], population_cell_id=2, source_col=1, baseline_platform_id=2, baseline_distance_m=0))
    rejects(owner, psycopg.errors.CheckViolation, "population_cell",
            **cell(model["dataset"], population_cell_id=2, source_col=1, baseline_platform_id=1))
    rejects(owner, psycopg.errors.CheckViolation, "population_cell",
            **cell(model["dataset"], population_cell_id=2, source_col=1, baseline_distance_m=0))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "run_platform", run_id=model["run_id"],
            run_platform_id=uuid4(), gis_dataset_id=model["dataset"], reference_platform_id=2,
            logical_key="foreign-reference", **POINT)
    rejects(owner, psycopg.errors.ForeignKeyViolation, "simulation_run",
            **run_values(model["other_dataset"], model["scenario"]))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "population_assignment",
            **assignment(model, gis_dataset_id=model["other_dataset"], population_cell_id=2))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "population_assignment",
            **assignment(model, population_cell_id=2))


@pytest.mark.parametrize("table", ["container", "population_assignment"])
def test_active_platform_and_run_scope(owner, model, table):
    values = (container if table == "container" else assignment)(model)
    for target, flags, error in (
        (model["inactive"], {}, psycopg.errors.ForeignKeyViolation),
        (model["inactive"], {"platform_active": False}, psycopg.errors.CheckViolation),
        (model["platform"], {"platform_active": False}, psycopg.errors.CheckViolation),
        (model["platform"], {"platform_active": None}, psycopg.errors.NotNullViolation),
        (model["foreign_platform"], {}, psycopg.errors.ForeignKeyViolation),
    ):
        rejects(owner, error, table, **(values | dict(run_platform_id=target) | flags))
    insert(owner, table, **values)


@pytest.mark.parametrize(("table", "overrides"), [
    ("container", {"capacity_ml": 0}),
    ("container", {"volume_ml": 11}),
    ("container", {"volume_ml": -1}),
    ("container", {"initial_volume_ml": 11}),
    ("container", {"excess_generated_ml": -1}),
    ("container", {"last_sequence": 1}),
    ("container", {"last_sequence": 0, "last_simulated_at": ORIGIN}),
    ("vehicle", {"capacity_ml": -1}),
    ("vehicle", {"load_ml": 21}),
    ("vehicle", {"initial_load_ml": -1}),
    ("vehicle", {"longitude": 181}),
    ("vehicle", {"latitude": float("inf")}),
    ("vehicle", {"longitude": float("nan")}),
    ("vehicle", {"last_sequence": 1, "last_simulated_at": "infinity"}),
    ("vehicle", {"status": "saturated"}),
    ("population_assignment", {"distance_m": float("inf")}),
    ("population_assignment", {"distance_m": float("nan")}),
    ("population_cell", {"estimated_population": "NaN"}),
    ("simulation_run", {"input_fingerprint": b"short"}),
    ("simulation_run", {"algorithm_versions": Jsonb([])}),
    ("simulation_run", {"status": "initialized", "initialized_at": ORIGIN}),
    ("simulation_run", {"status": "running", "input_fingerprint": bytes(32)}),
    ("simulation_run", {"status": "draft", "ended_at": LATER}),
    ("simulation_run", {"created_at": "infinity"}),
    ("simulation_run", {"draft_revision": -1}),
    ("simulation_run", {"state_version": -1}),
    ("simulation_run", {"status": "active"}),
    ("simulation_run", {"status": "completed", "input_fingerprint": bytes(32), "initialized_at": ORIGIN,
                        "ended_at": LATER}),
    ("simulation_run", {"status": "stopped", "input_fingerprint": bytes(32), "initialized_at": LATER,
                        "ended_at": ORIGIN}),
    ("simulation_run", {"status": "running", "input_fingerprint": bytes(32), "initialized_at": ORIGIN,
                        "simulated_at": "2026-01-02T00:00:00Z"}),
    ("gis_artifact", {"sha256": bytes(31)}),
    ("gis_artifact", {"relative_path": "../not-contained"}),
    ("gis_artifact", {"metadata": Jsonb(None)}),
])
def test_invalid_row_values(owner, model, table, overrides):
    fixtures = {
        "container": container(model),
        "vehicle": vehicle(model),
        "population_assignment": assignment(model),
        "population_cell": cell(model["dataset"], population_cell_id=8, source_col=7),
        "simulation_run": run_values(model["dataset"], model["scenario"]),
        "gis_artifact": dict(gis_dataset_id=model["dataset"], artifact_kind="synthetic", relative_path="data/example",
                             format="unknown", byte_size=1, sha256=bytes(32)),
    }
    rejects(owner, psycopg.errors.CheckViolation, table, **(fixtures[table] | overrides))


def test_sealed_shape_and_unique_container(owner, model):
    insert(owner, "simulation_run", **run_values(model["dataset"], model["scenario"], status="completed",
           simulated_at=LATER, initialized_at=ORIGIN, ended_at=LATER, input_fingerprint=bytes(32)))
    insert(owner, "container", **container(model))
    rejects(owner, psycopg.errors.UniqueViolation, "container", **container(model))
    insert(owner, "container", **container(model, fraction_code=RESIDUAL))


def request(model, container_id, **overrides):
    return dict(run_id=model["run_id"], request_id=uuid4(), container_id=container_id,
                fraction_code=PLASTIC, request_type="scheduled", priority=1,
                created_sim_at=ORIGIN, updated_sim_at=ORIGIN) | overrides


def route(model, vehicle_id, **overrides):
    return dict(run_id=model["run_id"], route_id=uuid4(), vehicle_id=vehicle_id, fraction_code=PLASTIC,
                geometry=GEOMETRY, planned_distance_m=100, created_sim_at=ORIGIN) | overrides


@pytest.fixture
def plan(owner, model):
    bin_row = container(model)
    insert(owner, "container", **bin_row)
    other_bin = container(model, run_id=model["other_run_id"], run_platform_id=model["foreign_platform"])
    insert(owner, "container", **other_bin)
    vehicles = [vehicle(model), vehicle(model), vehicle(model, fraction_code=RESIDUAL)]
    for row in vehicles:
        insert(owner, "vehicle", **row)
    vehicle_id, spare, residual_vehicle = [row["vehicle_id"] for row in vehicles]
    request_row = request(model, bin_row["container_id"])
    foreign_request = request(model, other_bin["container_id"], run_id=model["other_run_id"])
    insert(owner, "collection_request", **request_row)
    insert(owner, "collection_request", **foreign_request)
    route_row = route(model, vehicle_id)
    insert(owner, "route", **route_row)
    disposal = uuid4()
    insert(owner, "disposal_point", run_id=model["run_id"], disposal_point_id=disposal, logical_key="disposal",
           name="Synthetic", routing_node=9_000_000_000, **POINT)
    return model | dict(
        container_id=bin_row["container_id"], foreign_container=other_bin["container_id"],
        vehicle_id=vehicle_id, spare=spare, residual_vehicle=residual_vehicle,
        request_id=request_row["request_id"], foreign_request=foreign_request["request_id"],
        route_id=route_row["route_id"], disposal=disposal,
    )


def stop(plan, **overrides):
    return dict(run_id=plan["run_id"], route_id=plan["route_id"], stop_no=1,
                fraction_code=PLASTIC, request_id=plan["request_id"]) | overrides


@pytest.mark.parametrize("geometry", [
    {}, {"type": "LineString"}, {"type": "LineString", "coordinates": None},
    {"type": "LineString", "coordinates": []}, {"type": "LineString", "coordinates": [1, 2]},
    {"type": "LineString", "coordinates": [[1, 2], [1, None]]},
    {"type": "LineString", "coordinates": [[1, 2], [1, 2, 3]]},
    {"type": "Point", "coordinates": [1, 2]},
])
def test_invalid_route_geometry(owner, plan, geometry):
    rejects(owner, psycopg.errors.CheckViolation, "route",
            **route(plan, plan["vehicle_id"], geometry=Jsonb(geometry)))


def test_request_route_relationships_and_replacement(owner, plan):
    rejects(owner, psycopg.errors.ForeignKeyViolation, "collection_request",
            **request(plan, plan["container_id"], fraction_code=RESIDUAL, status="cancelled", closed_sim_at=ORIGIN))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "collection_request",
            **request(plan, plan["foreign_container"]))
    rejects(owner, psycopg.errors.UniqueViolation, "collection_request", **request(plan, plan["container_id"]))
    rejects(owner, psycopg.errors.CheckViolation, "collection_request",
            **request(plan, plan["container_id"], status="cancelled"))
    insert(owner, "collection_request", **request(plan, plan["container_id"], status="cancelled", closed_sim_at=ORIGIN))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "route", **route(plan, plan["residual_vehicle"]))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "route",
            **route(plan, plan["residual_vehicle"], fraction_code=RESIDUAL, replaces_route_id=plan["route_id"]))
    self_link = uuid4()
    rejects(owner, psycopg.errors.CheckViolation, "route",
            **route(plan, plan["vehicle_id"], route_id=self_link, replaces_route_id=self_link))
    foreign_vehicle = vehicle(plan, run_id=plan["other_run_id"])
    insert(owner, "vehicle", **foreign_vehicle)
    foreign_route = route(plan, foreign_vehicle["vehicle_id"], run_id=plan["other_run_id"])
    insert(owner, "route", **foreign_route)
    rejects(owner, psycopg.errors.ForeignKeyViolation, "route",
            **route(plan, plan["spare"], replaces_route_id=foreign_route["route_id"]))
    insert(owner, "route", **route(plan, plan["spare"], replaces_route_id=plan["route_id"]))
    rejects(owner, psycopg.errors.CheckViolation, "route", **route(plan, plan["vehicle_id"], status="active"))
    insert(owner, "route", **route(plan, plan["vehicle_id"], status="active", activated_sim_at=ORIGIN))
    rejects(owner, psycopg.errors.UniqueViolation, "route",
            **route(plan, plan["vehicle_id"], status="active", activated_sim_at=ORIGIN))


def test_stop_exclusive_order_and_reservation(owner, plan):
    rejects(owner, psycopg.errors.CheckViolation, "route_stop", **stop(plan, request_id=None))
    rejects(owner, psycopg.errors.CheckViolation, "route_stop", **stop(plan, disposal_point_id=plan["disposal"]))
    rejects(owner, psycopg.errors.ForeignKeyViolation, "route_stop", **stop(plan, request_id=plan["foreign_request"]))
    insert(owner, "route_stop", **stop(plan))
    rejects(owner, psycopg.errors.UniqueViolation, "route_stop",
            **stop(plan, request_id=None, disposal_point_id=plan["disposal"]))
    rejects(owner, psycopg.errors.UniqueViolation, "route_stop", **stop(plan, stop_no=2))
    insert(owner, "route_stop", **stop(plan, stop_no=2, status="superseded"))
    insert(owner, "route_stop", **stop(plan, stop_no=3, request_id=None, disposal_point_id=plan["disposal"]))


def attempt(plan, **overrides):
    return dict(run_id=plan["run_id"], operation_id=uuid4(), route_id=plan["route_id"],
                stop_no=1, attempt_no=1, command_id=uuid4()) | overrides


def test_operation_idempotency_and_uniqueness(owner, plan):
    insert(owner, "route_stop", **stop(plan))
    insert(owner, "route_stop", **stop(plan, stop_no=2, request_id=None, disposal_point_id=plan["disposal"]))
    first = attempt(plan)
    insert(owner, "collection_operation", **first)
    rejects(owner, psycopg.errors.UniqueViolation, "collection_operation", **attempt(plan, attempt_no=2))
    rejects(owner, psycopg.errors.UniqueViolation, "collection_operation",
            **attempt(plan, stop_no=2, command_id=first["command_id"]))
    owner.execute("UPDATE wasteoptima.collection_operation SET status = 'failed', failure_code = 'fixture', "
                  "finished_sim_at = %s WHERE operation_id = %s", (ORIGIN, first["operation_id"]))
    outcome = dict(status="succeeded", actual_volume_ml=0, started_sim_at=ORIGIN, finished_sim_at=LATER)
    confirmation = uuid4()
    insert(owner, "collection_operation", **attempt(plan, attempt_no=2, confirmation_message_id=confirmation, **outcome))
    rejects(owner, psycopg.errors.UniqueViolation, "collection_operation", **attempt(plan, attempt_no=3, **outcome))
    rejects(owner, psycopg.errors.UniqueViolation, "collection_operation",
            **attempt(plan, stop_no=2, confirmation_message_id=confirmation, **outcome))
    insert(owner, "collection_operation", **attempt(plan, stop_no=2, **outcome))


@pytest.mark.parametrize("outcome", [
    {"status": "succeeded", "finished_sim_at": LATER, "started_sim_at": ORIGIN},
    {"status": "succeeded", "finished_sim_at": LATER, "actual_volume_ml": 0},
    {"status": "succeeded", "started_sim_at": ORIGIN, "actual_volume_ml": 0},
    {"status": "succeeded", "finished_sim_at": ORIGIN, "started_sim_at": LATER, "actual_volume_ml": 0},
    {"status": "failed", "finished_sim_at": LATER},
    {"status": "failed", "failure_code": "fixture"},
    {"status": "failed", "failure_code": "fixture", "finished_sim_at": LATER, "actual_volume_ml": 1},
    {"status": "cancelled", "finished_sim_at": LATER, "actual_volume_ml": 0},
    {"status": "pending", "finished_sim_at": LATER},
    {"status": "executing"},
])
def test_operation_outcome_matrix(owner, plan, outcome):
    insert(owner, "route_stop", **stop(plan))
    rejects(owner, psycopg.errors.CheckViolation, "collection_operation", **attempt(plan, **outcome))


def test_concurrent_active_requests(migrated):
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        model = seed_reference_and_runs(connection)
        bin_row = container(model)
        insert(connection, "container", **bin_row)
    attempting = Event()

    def competing_insert():
        with connect_fixture() as connection, connection.transaction():
            connection.execute("SET LOCAL ROLE wasteoptima_owner")
            attempting.set()
            insert(connection, "collection_request", **request(model, bin_row["container_id"]))

    with ThreadPoolExecutor(max_workers=1) as pool, connect_fixture() as winner:
        with winner.transaction():
            winner.execute("SET LOCAL ROLE wasteoptima_owner")
            insert(winner, "collection_request", **request(model, bin_row["container_id"]))
            contender = pool.submit(competing_insert)
            assert attempting.wait(10)
            for _ in range(100):
                waiting = winner.execute(
                    "SELECT EXISTS (SELECT FROM pg_locks WHERE locktype = 'transactionid' AND NOT granted)"
                ).fetchone()[0]
                if waiting:
                    break
                sleep(0.03)
            assert waiting
        with pytest.raises(psycopg.errors.UniqueViolation):
            contender.result(timeout=10)
