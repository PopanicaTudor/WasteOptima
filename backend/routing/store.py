from uuid import UUID, uuid4, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.telemetry.store import lock_run

from .greedy import assign
from .roads import PlanningError, Roads


_RELEASE = """
    SELECT r.gis_dataset_id, d.fingerprint, a.relative_path, a.format, a.crs, a.byte_size, a.sha256
    FROM wasteoptima.simulation_run r
    JOIN wasteoptima.gis_dataset_version d USING (gis_dataset_id)
    JOIN wasteoptima.gis_artifact a USING (gis_dataset_id)
    WHERE r.run_id = %s AND a.artifact_kind = 'graph_routable'
"""
_VEHICLES = """
    SELECT vehicle_id, fraction_code, capacity_ml, load_ml, status, longitude, latitude,
           EXISTS (SELECT 1 FROM wasteoptima.route p WHERE p.run_id = v.run_id AND p.vehicle_id = v.vehicle_id
                   AND p.status IN ('planned', 'active')) AS has_route
    FROM wasteoptima.vehicle v WHERE run_id = %s
"""
_TARGETS = """
    FROM wasteoptima.container c
    JOIN wasteoptima.run_platform p USING (run_id, run_platform_id)
"""
_REQUESTS = """
    SELECT q.request_id, q.priority, q.created_sim_at, c.fraction_code, c.volume_ml,
           c.status AS container_status, p.is_active, p.routing_node,
           EXISTS (SELECT 1 FROM wasteoptima.route_stop s WHERE s.run_id = q.run_id AND s.request_id = q.request_id
                   AND s.status IN ('planned', 'in_progress')) AS has_reservation
""" + _TARGETS + """
    JOIN wasteoptima.collection_request q USING (run_id, container_id)
    WHERE q.run_id = %s AND q.status = 'pending'
"""
_DEMO_TARGETS = """
    SELECT c.container_id, c.fraction_code, c.volume_ml, c.status AS container_status, p.is_active, p.routing_node
""" + _TARGETS + " WHERE c.run_id = %s AND c.container_id = ANY(%s) ORDER BY c.container_id"
_DEMO_INSERT = """
    INSERT INTO wasteoptima.collection_request
           (run_id, request_id, container_id, fraction_code, request_type, priority, created_sim_at, updated_sim_at)
    VALUES (%(run_id)s, %(request_id)s, %(container_id)s, %(fraction_code)s,
            'scheduled', %(priority)s, %(created_sim_at)s, %(created_sim_at)s)
"""


def _read_release(cursor, run_id):
    row = cursor.execute(_RELEASE, (run_id,)).fetchone()
    if row is None:
        raise PlanningError("The simulation run or its approved routable graph artifact was not found.")
    return row


def read_release(connection, run_id):
    with connection.cursor(row_factory=dict_row, binary=True) as cursor:
        return _read_release(cursor, run_id)


def _demo_requests(cursor, run_id, containers, simulated_at):
    if not containers:
        return []
    rows = cursor.execute(_DEMO_TARGETS, (run_id, containers)).fetchall()
    if len(rows) != len(containers) or any(
        row["container_status"] != "available" or not row["is_active"] for row in rows
    ):
        raise PlanningError("Demo requests must reference available containers on active platforms in this run.")
    identifiers = {container: uuid5(run_id, f"t19-scheduled:{container}") for container in containers}
    existing = cursor.execute(
        """SELECT container_id FROM wasteoptima.collection_request
           WHERE run_id = %s AND container_id = ANY(%s)
             AND (status IN ('pending', 'assigned', 'in_progress') OR request_id = ANY(%s))""",
        (run_id, containers, list(identifiers.values())),
    ).fetchall()
    blocked = {row["container_id"] for row in existing}
    return [
        row | {"run_id": run_id, "request_id": identifiers[row["container_id"]], "priority": 0,
               "created_sim_at": simulated_at, "has_reservation": False}
        for row in rows if row["container_id"] not in blocked
    ]


def _save_route(cursor, run_id, simulated_at, plan):
    route_id = uuid4()
    cursor.execute(
        """INSERT INTO wasteoptima.route
                  (run_id, route_id, vehicle_id, fraction_code, geometry, planned_distance_m, created_sim_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (run_id, route_id, plan.vehicle_id, plan.fraction, Jsonb(plan.geometry), plan.distance_m, simulated_at),
    )
    cursor.executemany(
        """INSERT INTO wasteoptima.route_stop (run_id, route_id, stop_no, fraction_code, request_id)
           VALUES (%s, %s, %s, %s, %s)""",
        [(run_id, route_id, number, plan.fraction, request) for number, request in enumerate(plan.stops, 1)],
    )
    cursor.execute(
        """UPDATE wasteoptima.collection_request SET status = 'assigned', updated_sim_at = GREATEST(updated_sim_at, %s)
           WHERE run_id = %s AND request_id = ANY(%s) AND status = 'pending'""",
        (simulated_at, run_id, plan.stops),
    )
    if cursor.rowcount != len(plan.stops):
        raise PlanningError("A request changed during planning. Retry from the current state.")
    return route_id


def plan_run(connection, run_id: UUID, roads: Roads, release: dict, *, apply=False, demo_containers=()):
    containers = list(dict.fromkeys(demo_containers))
    if len(containers) > 10:
        raise PlanningError("Choose at most ten demo containers.")
    with connection.transaction(), connection.cursor(row_factory=dict_row, binary=True) as cursor:
        mode = "READ COMMITTED READ WRITE" if apply else "REPEATABLE READ READ ONLY"
        cursor.execute("SET TRANSACTION ISOLATION LEVEL " + mode)
        cursor.execute("SET LOCAL search_path = pg_catalog, pg_temp")
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute("SET LOCAL statement_timeout = '15s'")
        if apply:
            lock_run(cursor, run_id)
        if _read_release(cursor, run_id) != release:
            raise PlanningError("The simulation graph release changed before planning.")
        run = cursor.execute(
            "SELECT status, simulated_at, state_version FROM wasteoptima.simulation_run WHERE run_id = %s", (run_id,),
        ).fetchone()
        if apply and run["status"] not in ("initialized", "running", "paused"):
            raise PlanningError("Persisted planning requires an initialized, running or paused run.")
        vehicles = cursor.execute(_VEHICLES, (run_id,)).fetchall()
        requests = cursor.execute(_REQUESTS, (run_id,)).fetchall()
        demo = _demo_requests(cursor, run_id, containers, run["simulated_at"])
        plans, pending = assign(roads, vehicles, requests + demo)
        routes = []
        if apply and demo:
            cursor.executemany(_DEMO_INSERT, demo)
        for plan in plans:
            route_id = _save_route(cursor, run_id, run["simulated_at"], plan) if apply else None
            routes.append({
                "route_id": route_id, "vehicle_id": plan.vehicle_id, "fraction_code": plan.fraction,
                "planned_distance_m": plan.distance_m, "reserved_volume_ml": str(plan.reserved_ml),
                "requests": plan.stops,
            })
        version = run["state_version"]
        if apply and (routes or demo):
            cursor.execute("UPDATE wasteoptima.simulation_run SET state_version = state_version + 1 WHERE run_id = %s", (run_id,))
            version += 1
        return {
            "run_id": run_id, "run_status": run["status"], "state_version": str(version), "applied": apply,
            "demo_requests": [row["request_id"] for row in demo],
            "routes": routes,
            "unassigned": [{"request_id": request, "reason": reason} for request, reason in pending.items()],
        }
