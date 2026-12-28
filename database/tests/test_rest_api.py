import os
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from backend.app import create_app
from backend.app import routes
from database.test_connection import connect_fixture
from database.tests.test_schema_constraints import ORIGIN, container, insert, make_platform, make_release, run_values, vehicle


LONGITUDE = 26.123456789012344
ROUTING_NODE = 9_007_199_254_740_993
GEOMETRY = {"type": "LineString", "coordinates": [[LONGITUDE, 44.4], [26.2, 44.5]]}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    app = create_app()
    app.config.update(TESTING=True, DATABASE_URL=None)
    monkeypatch.setattr(routes, "run_read_status", lambda _header, _firebase: 200)
    return app


@pytest.fixture
def client(migrated, app):
    with connect_fixture("wasteoptima_app") as connection:
        params = connection.info.get_parameters()
    params["options"] += " -c extra_float_digits=0"
    app.config["DATABASE_URL"] = make_conninfo(password=os.environ["WASTEOPTIMA_TEST_APP_PASSWORD"], **params)
    return app.test_client()


@pytest.fixture
def api_data(migrated):
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        previous = make_release(connection, b"o")
        current = make_release(connection, b"n")
        connection.execute(
            "UPDATE wasteoptima.gis_dataset_version SET imported_at = %s WHERE gis_dataset_id = %s",
            (ORIGIN, previous),
        )
        make_platform(connection, previous, name="Old platform")
        make_platform(connection, previous, number=3)
        make_platform(connection, current, number=2)
        make_platform(connection, current, name="Hârtie și carton", longitude=LONGITUDE, routing_node=ROUTING_NODE)
        scenario = uuid4()
        insert(connection, "simulation_scenario", scenario_id=scenario, gis_dataset_id=current,
               name="Synthetic scenario", configuration=Jsonb({}))
        first = run_values(current, scenario, seed=ROUTING_NODE)
        second = run_values(current, scenario, strategy="optimized")
        empty = run_values(current, scenario)
        for run in (first, second, empty):
            insert(connection, "simulation_run", **run)
        shared = {"platform": uuid4(), "container_id": uuid4(), "vehicle_id": uuid4(), "route_id": uuid4()}
        for run, longitude, volume in ((first, LONGITUDE, 5), (second, 26.2, 9)):
            model = {"run_id": run["run_id"], "platform": shared["platform"]}
            insert(connection, "run_platform", run_id=model["run_id"], run_platform_id=model["platform"],
                   gis_dataset_id=current, reference_platform_id=1, logical_key="test-site",
                   longitude=longitude, latitude=44.4, routing_node=ROUTING_NODE)
            insert(connection, "container", **container(model, container_id=shared["container_id"], volume_ml=volume))
            insert(connection, "vehicle", **vehicle(model, vehicle_id=shared["vehicle_id"],
                                                      longitude=longitude, load_ml=volume,
                                                      logical_key="vehicle-1" if run is first else "vehicle-2"))
            insert(connection, "route", run_id=model["run_id"], route_id=shared["route_id"],
                   vehicle_id=shared["vehicle_id"], fraction_code="PLASTIC_METAL", geometry=Jsonb(GEOMETRY),
                   planned_distance_m=123.25, created_sim_at=ORIGIN)
    return current, first, second, empty, shared


def get_data(client, path):
    response = client.get("/api/v1" + path)
    assert response.status_code == 200
    assert response.is_json
    return response.get_json()["data"]


def test_empty_platform_and_run_collections(client):
    assert get_data(client, "/gis/platforms") == []
    assert get_data(client, "/runs") == []


def test_latest_platforms_and_exact_coordinates(client, api_data):
    dataset, *_ = api_data
    rows = get_data(client, "/gis/platforms")
    assert [row["source_platform_id"] for row in rows] == [1, 2]
    platform = get_data(client, "/gis/platforms/1")
    assert platform == rows[0]
    assert platform["gis_dataset_id"] == str(dataset)
    assert platform["name"] == "Hârtie și carton"
    assert platform["nearest_node_in_scc"] is True
    assert platform["longitude"].hex() == LONGITUDE.hex()
    assert platform["routing_node"] == str(ROUTING_NODE)
    assert client.get("/api/v1/gis/platforms/3").status_code == 404


def test_runs_list_detail_and_json_serialization(client, api_data):
    dataset, first, second, empty, _ = api_data
    rows = get_data(client, "/runs")
    assert [row["run_id"] for row in rows] == sorted(str(run["run_id"]) for run in (first, second, empty))
    run = get_data(client, f"/runs/{first['run_id']}")
    assert run in rows
    assert run["scenario_id"] == str(first["scenario_id"])
    assert run["gis_dataset_id"] == str(dataset)
    assert run["simulated_at"] == "2026-01-01T00:00:00Z"
    assert run["initialized_at"] is None
    assert run["seed"] == str(ROUTING_NODE)


@pytest.mark.parametrize(("resource", "key"), [
    ("containers", "container_id"), ("vehicles", "vehicle_id"), ("routes", "route_id"),
])
def test_run_child_collections_are_isolated(client, api_data, resource, key):
    _, first, second, empty, shared = api_data
    assert get_data(client, f"/runs/{empty['run_id']}/{resource}") == []
    for run, longitude, volume in ((first, LONGITUDE, "5"), (second, 26.2, "9")):
        rows = get_data(client, f"/runs/{run['run_id']}/{resource}")
        assert len(rows) == 1
        item = rows[0]
        assert item["run_id"] == str(run["run_id"])
        assert item[key] == str(shared[key])
        if resource == "containers":
            assert item["run_platform_id"] == str(shared["platform"])
            assert item["longitude"].hex() == longitude.hex()
            assert item["volume_ml"] == volume
        elif resource == "vehicles":
            assert item["longitude"] == longitude
            assert item["load_ml"] == volume
        else:
            assert item["geometry"] == GEOMETRY
            assert item["planned_distance_m"] == 123.25
            assert item["created_sim_at"] == "2026-01-01T00:00:00Z"


def test_routes_include_same_run_disposal_coordinates_and_preserve_order(client, api_data):
    _, first, second, empty, shared = api_data
    disposal_id = uuid4()
    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        for run, name, longitude in ((first, "Transfer", 26.1), (second, "Storage", 26.3)):
            run_id = run["run_id"]
            insert(connection, "disposal_point", run_id=run_id, disposal_point_id=disposal_id,
                   name=name, logical_key="disposal-1", longitude=longitude, latitude=44.5, routing_node=1)
            insert(connection, "route_stop", run_id=run_id, route_id=shared["route_id"], stop_no=3,
                   fraction_code="PLASTIC_METAL", disposal_point_id=disposal_id, planned_sim_at=ORIGIN)
        request_id = uuid4()
        insert(connection, "collection_request", run_id=first["run_id"], request_id=request_id,
               container_id=shared["container_id"], fraction_code="PLASTIC_METAL", request_type="scheduled",
               priority=0, created_sim_at=ORIGIN, updated_sim_at=ORIGIN)
        insert(connection, "route_stop", run_id=first["run_id"], route_id=shared["route_id"], stop_no=1,
               fraction_code="PLASTIC_METAL", request_id=request_id)

    (route,) = get_data(client, f"/runs/{first['run_id']}/routes")
    assert route["geometry"] == GEOMETRY
    assert route["vehicle_logical_key"] == "vehicle-1"
    pickup, disposal = route["stops"]
    assert [pickup["stop_no"], disposal["stop_no"]] == [1, 3]
    assert pickup["platform_logical_key"] == "test-site" and pickup["reference_platform_id"] == 1
    assert pickup["container_id"] == str(shared["container_id"]) and pickup["disposal_point_name"] is None
    assert disposal == {
        "stop_no": 3, "status": "planned", "fraction_code": "PLASTIC_METAL", "request_id": None,
        "disposal_point_id": str(disposal_id), "disposal_point_name": "Transfer", "container_id": None,
        "run_platform_id": None, "platform_label": None, "platform_logical_key": None, "reference_platform_id": None,
        "longitude": 26.1, "latitude": 44.5, "routing_node": None, "planned_sim_at": "2026-01-01T00:00:00.000000Z",
    }
    (other,) = get_data(client, f"/runs/{second['run_id']}/routes")
    assert other["stops"][0]["disposal_point_name"] == "Storage"
    assert other["stops"][0]["longitude"] == 26.3
    assert get_data(client, f"/runs/{empty['run_id']}/routes") == []


def test_operation_history_reads_terminal_attempts_in_order(client, api_data):
    _, first, second, empty, shared = api_data
    run_id = first["run_id"]
    assert get_data(client, f"/runs/{run_id}/operations") == []  # A planned route alone has no history.

    with connect_fixture() as connection, connection.transaction():
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        for run in (first, second):
            run = run["run_id"]
            request_id = uuid4()
            insert(connection, "collection_request", run_id=run, request_id=request_id,
                   container_id=shared["container_id"], fraction_code="PLASTIC_METAL", request_type="scheduled",
                   priority=0, created_sim_at=ORIGIN, updated_sim_at=ORIGIN)
            insert(connection, "route_stop", run_id=run, route_id=shared["route_id"], stop_no=1,
                   fraction_code="PLASTIC_METAL", request_id=request_id)
        disposal_id = uuid4()
        insert(connection, "disposal_point", run_id=run_id, disposal_point_id=disposal_id,
               logical_key="disposal-1", name="Transfer station", longitude=26.2, latitude=44.5, routing_node=1)
        insert(connection, "route_stop", run_id=run_id, route_id=shared["route_id"], stop_no=2,
               fraction_code="PLASTIC_METAL", disposal_point_id=disposal_id)

        def add_attempt(run, operation_no, status, *, stop=1, **fields):
            insert(connection, "collection_operation", run_id=run, operation_id=UUID(int=operation_no),
                   route_id=shared["route_id"], stop_no=stop, attempt_no=operation_no, status=status,
                   command_id=uuid4(), incident_details=Jsonb({"private": True}), **fields)

        finish = datetime.fromisoformat(ORIGIN) + timedelta(seconds=5)
        add_attempt(run_id, 3, "failed", finished_sim_at=ORIGIN, failure_code="blocked")
        add_attempt(run_id, 1, "succeeded", actual_volume_ml=ROUTING_NODE, started_sim_at=ORIGIN,
                    finished_sim_at=finish, confirmation_message_id=uuid4())
        add_attempt(run_id, 2, "cancelled", stop=2, finished_sim_at=finish)
        add_attempt(run_id, 4, "executing", started_sim_at=finish)
        add_attempt(second["run_id"], 1, "succeeded", actual_volume_ml=0, started_sim_at=ORIGIN, finished_sim_at=finish)

    rows = get_data(client, f"/runs/{run_id}/operations")
    assert [row["operation_id"] for row in rows] == [str(UUID(int=no)) for no in (1, 2, 3)]
    success, cancelled, failed = rows
    assert success == {
        "run_id": str(run_id), "operation_id": str(UUID(int=1)), "route_id": str(shared["route_id"]),
        "stop_no": 1, "attempt_no": 1, "fraction_code": "PLASTIC_METAL", "vehicle_id": str(shared["vehicle_id"]),
        "vehicle_logical_key": "vehicle-1", "request_id": success["request_id"],
        "container_id": str(shared["container_id"]), "run_platform_id": str(shared["platform"]),
        "reference_platform_id": 1, "platform_logical_key": "test-site", "platform_label": None,
        "disposal_point_id": None, "disposal_point_name": None, "longitude": LONGITUDE, "latitude": 44.4,
        "status": "succeeded", "actual_volume_ml": str(ROUTING_NODE), "started_sim_at": "2026-01-01T00:00:00Z",
        "finished_sim_at": "2026-01-01T00:00:05Z", "failure_code": None,
    }
    assert UUID(success["request_id"])
    assert cancelled["status"] == "cancelled" and cancelled["disposal_point_id"] == str(disposal_id)
    assert cancelled["disposal_point_name"] == "Transfer station" and cancelled["longitude"] == 26.2
    assert cancelled["run_platform_id"] is None and cancelled["container_id"] is None
    assert cancelled["failure_code"] is None and cancelled["actual_volume_ml"] is None
    assert failed["status"] == "failed" and failed["failure_code"] == "blocked"
    assert failed["started_sim_at"] is None and failed["actual_volume_ml"] is None
    (other,) = get_data(client, f"/runs/{second['run_id']}/operations")
    assert other["actual_volume_ml"] == "0" and other["vehicle_logical_key"] == "vehicle-2"
    assert get_data(client, f"/runs/{empty['run_id']}/operations") == []


@pytest.mark.parametrize("path", [
    "/gis/platforms/0", "/gis/platforms/-1", "/gis/platforms/2147483648", "/gis/platforms/not-an-id",
    "/runs/no-id", "/runs/no-id/containers", "/runs/no-id/vehicles", "/runs/no-id/routes", "/runs/no-id/operations",
])
def test_invalid_identifiers_are_rejected_before_connection(app, path, monkeypatch):
    def unexpected_query(*args, **kwargs):
        pytest.fail("The invalid ID reached the database.")

    monkeypatch.setattr(routes, "fetch_rows", unexpected_query)
    response = app.test_client().get("/api/v1" + path)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_id"


def test_missing_platform_run_and_children(client):
    missing = f"/runs/{uuid4()}"
    for path in ("/gis/platforms/1", missing, missing + "/containers", missing + "/vehicles", missing + "/routes",
                 missing + "/operations"):
        response = client.get("/api/v1" + path)
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(("exception", "status", "code"), [
    (psycopg.OperationalError, 503, "database_unavailable"),
    (psycopg.errors.InsufficientPrivilege, 500, "database_error"),
])
def test_database_errors_are_sanitized(app, monkeypatch, caplog, exception, status, code):
    def unavailable(*args, **kwargs):
        raise exception("Synthetic secret and internal database detail")

    monkeypatch.setattr(routes, "fetch_rows", unavailable)
    response = app.test_client().get("/api/v1/runs")
    assert response.status_code == status
    assert response.get_json()["error"]["code"] == code
    assert "Synthetic secret" not in response.get_data(as_text=True) + caplog.text
