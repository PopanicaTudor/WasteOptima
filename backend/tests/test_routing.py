import hashlib
from datetime import datetime, timezone
from uuid import UUID

import networkx as nx
import pytest

from backend.routing.greedy import assign
from backend.routing.roads import GRAPH_LOCATOR, PlanningError, Roads, load_roads


AT = datetime(2026, 12, 16, tzinfo=timezone.utc)


def graph():
    source = nx.MultiDiGraph(crs="epsg:4326")
    for node in range(1, 6):
        source.add_node(node, x=26 + node * 0.001, y=44.4)
    source.add_edge(1, 2, key=8, length=20)
    source.add_edge(1, 2, key=1, length=10, geometry="LINESTRING (26.002 44.4, 26.0015 44.4002, 26.001 44.4)")
    source.add_edge(1, 2, key=0, length=10, geometry="LINESTRING (26.001 44.4, 26.0015 44.4001, 26.002 44.4)")
    source.add_edge(2, 3, length=8)
    source.add_edge(4, 2, length=7)
    return source


def artifact(path):
    raw = path.read_bytes()
    return {"relative_path": GRAPH_LOCATOR, "format": "GraphML", "crs": "EPSG:4326",
            "byte_size": len(raw), "sha256": hashlib.sha256(raw).digest()}


def vehicle(number, node=1, **overrides):
    return {"vehicle_id": UUID(int=number), "fraction_code": "PLASTIC_METAL", "capacity_ml": 10,
            "load_ml": 0, "status": "idle", "longitude": 26 + node * 0.001,
            "latitude": 44.4, "has_route": False} | overrides


def request(number, node, volume, **overrides):
    return {"request_id": UUID(int=number), "fraction_code": "PLASTIC_METAL", "priority": 0,
            "created_sim_at": AT, "routing_node": node, "is_active": True, "volume_ml": volume,
            "has_reservation": False, "container_status": "available"} | overrides


def test_directed_paths_and_parallel_edge_geometry():
    roads = Roads(graph())
    distance, points = roads.path(1, 3)
    assert distance == 18
    assert points == [(26.001, 44.4), (26.0015, 44.4001), (26.002, 44.4), (26.003, 44.4)]
    assert roads.path(3, 1) is None
    assert roads.path(1, 99) is None
    assert roads.path(2, 2) == (0, [(26.002, 44.4)])

    source = graph()
    source.remove_edge(1, 2, 0)
    assert Roads(source).path(1, 2)[1] == [(26.001, 44.4), (26.0015, 44.4002), (26.002, 44.4)]


@pytest.mark.parametrize("parts", [
    "(26.001 44.4, 26.0012 44.4001, 26.0014 44.4), (26.0014 44.4, 26.0017 44.4002, 26.002 44.4)",
    "(26.001 44.4, 26.0012 44.4001, 26.0014 44.4), (26.0017 44.4002, 26.0014 44.4), (26.0017 44.4002, 26.002 44.4)",
    "(26.002 44.4, 26.0017 44.4002, 26.0014 44.4), (26.001 44.4, 26.0012 44.4001, 26.0014 44.4)",
], ids=["ordered", "reversed-middle-component", "reordered-with-reversed-component"])
def test_connected_multipart_edge_preserves_direction_and_distance(tmp_path, parts):
    source = graph()
    source[1][2][0]["geometry"] = f"MULTILINESTRING ({parts})"
    path = tmp_path / "roads.graphml"
    nx.write_graphml(source, path)
    roads = load_roads(path, artifact(path))

    assert roads.path(1, 3) == (18, [
        (26.001, 44.4), (26.0012, 44.4001), (26.0014, 44.4),
        (26.0017, 44.4002), (26.002, 44.4), (26.003, 44.4),
    ])
    assert roads.path(3, 1) is None


def test_closed_multipart_edge_starts_at_its_osm_node():
    source = graph()
    source.add_edge(1, 1, length=10, geometry=(
        "MULTILINESTRING ((26.001 44.4, 26.0008 44.4), (26.0008 44.4, 26.0009 44.4001, 26.001 44.4))"
    ))
    assert Roads(source).graph[1][1][0]["points"] == (
        (26.001, 44.4), (26.0008, 44.4), (26.0009, 44.4001), (26.001, 44.4),
    )


@pytest.mark.parametrize(("geometry", "message"), [
    ("MULTILINESTRING ((26.001 44.4, 26.0014 44.4), (26.00140001 44.4, 26.002 44.4))", "connected line"),
    ("MULTILINESTRING ((26.001 44.4, 26.002 44.4), (26.003 44.4, 26.004 44.4, 26.003 44.4))", "connected line"),
    ("MULTILINESTRING ((26.001 44.4, 26.0014 44.4), (26.0014 44.4, 26.0021 44.4))", "endpoints"),
    ("MULTILINESTRING ((26.001 44.4, 26.0014 44.4), (26.0014 44.4, 26.0014 44.4))", "Invalid 2D multipart"),
    ("MULTILINESTRING EMPTY", "Invalid 2D multipart"),
], ids=["gap", "disconnected-loop", "wrong-endpoint", "degenerate-component", "empty"])
def test_rejects_invalid_multipart_edges(geometry, message):
    source = graph()
    source[1][2][0]["geometry"] = geometry
    with pytest.raises(PlanningError, match=message):
        Roads(source)


def test_order_capacity_fraction_and_unreachable_requests():
    roads = Roads(graph())
    vehicles = [vehicle(2), vehicle(1), vehicle(3, 4, status="unavailable"), vehicle(4, 4, has_route=True),
                vehicle(5, 4, fraction_code="RESIDUAL")]
    requests = [request(13, 3, 6), request(15, 5, 1), request(11, 2, 6, priority=3),
                request(12, 3, 4, priority=2), request(14, 3, 5), request(16, 2, 1, fraction_code="BIODEGRADABLE")]
    plans, pending = assign(roads, vehicles, requests)
    assert [(plan.vehicle_id.int, [item.int for item in plan.stops], plan.reserved_ml, plan.distance_m)
            for plan in plans] == [(1, [11, 12], 10, 18), (2, [13], 6, 18)]
    assert pending == {UUID(int=14): "insufficient_capacity", UUID(int=15): "unreachable",
                       UUID(int=16): "no_idle_compatible_vehicle"}
    assert assign(roads, vehicles[::-1], requests[::-1]) == (plans, pending)


def test_greedy_chooses_shorter_leg_and_preserves_same_node_stop():
    plans, pending = assign(Roads(graph()), [vehicle(1), vehicle(2, 2)], [request(11, 2, 1)])
    assert not pending
    assert plans[0].vehicle_id == UUID(int=2) and plans[0].distance_m == 0
    assert plans[0].geometry["coordinates"] == [(26.002, 44.4), (26.002, 44.4)]


@pytest.mark.parametrize("changes", [{"length": float("nan")}, {"length": -1},
                                    {"geometry": "LINESTRING (0 0, 1 1)"}])
def test_rejects_bad_edges(changes):
    source = graph()
    source[1][2][0].update(changes)
    with pytest.raises(PlanningError, match="Invalid road"):
        Roads(source)


def test_graphml_must_match_size_hash_and_release_metadata(tmp_path):
    path = tmp_path / "roads.graphml"
    nx.write_graphml(graph(), path)
    metadata = artifact(path)
    assert load_roads(path, metadata).path(1, 2)[0] == 10
    for change in ({"sha256": bytes(32)}, {"byte_size": 0}, {"relative_path": "different.graphml"}):
        with pytest.raises(PlanningError):
            load_roads(path, metadata | change)
