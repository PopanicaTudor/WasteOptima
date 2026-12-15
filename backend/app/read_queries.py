"""Queries for the reference GIS layer and the read-only simulation API."""

_CURRENT_PLATFORMS = """
    SELECT p.gis_dataset_id, d.version_label, p.source_platform_id, p.name,
           p.longitude, p.latitude, p.nearest_node::text, p.routing_node::text,
           p.nearest_node_in_scc, p.road_distance_m, p.routable_road_distance_m,
           p.routing_node_distance_m
    FROM (
        SELECT gis_dataset_id, version_label
        FROM wasteoptima.gis_dataset_version
        ORDER BY imported_at DESC, gis_dataset_id DESC LIMIT 1
    ) AS d
    JOIN wasteoptima.collection_platform AS p ON p.gis_dataset_id = d.gis_dataset_id
"""
PLATFORMS = _CURRENT_PLATFORMS + "ORDER BY p.source_platform_id"
PLATFORM = _CURRENT_PLATFORMS + "WHERE p.source_platform_id = %s"

_RUNS = """
    SELECT run_id, scenario_id, gis_dataset_id, strategy, status, seed::text,
           sim_start_at, simulated_at, horizon_ms::text, telemetry_interval_ms,
           threshold_basis_points, state_version::text, created_at, initialized_at, ended_at
    FROM wasteoptima.simulation_run
"""
RUNS = _RUNS + "ORDER BY created_at DESC, run_id"
RUN = _RUNS + "WHERE run_id = %s"

# The parent row distinguishes an empty collection from a missing run in one query.
CONTAINERS = """
    SELECT r.run_id, c.container_id, c.run_platform_id, p.reference_platform_id,
           p.label AS platform_label, p.longitude, p.latitude, p.routing_node::text,
           c.fraction_code, c.capacity_ml::text, c.initial_volume_ml::text, c.volume_ml::text,
           c.excess_generated_ml::text, c.status, c.last_simulated_at
    FROM wasteoptima.simulation_run AS r
    LEFT JOIN wasteoptima.container AS c ON c.run_id = r.run_id
    LEFT JOIN wasteoptima.run_platform AS p
        ON p.run_id = c.run_id AND p.run_platform_id = c.run_platform_id
    WHERE r.run_id = %s
    ORDER BY c.container_id
"""

VEHICLES = """
    SELECT r.run_id, v.vehicle_id, v.logical_key, v.fraction_code, v.capacity_ml::text,
           v.initial_load_ml::text, v.load_ml::text, v.initial_node::text, v.longitude,
           v.latitude, v.distance_travelled_mm::text, v.status, v.last_simulated_at
    FROM wasteoptima.simulation_run AS r
    LEFT JOIN wasteoptima.vehicle AS v ON v.run_id = r.run_id
    WHERE r.run_id = %s
    ORDER BY v.vehicle_id
"""

ROUTES = """
    SELECT r.run_id, p.route_id, p.vehicle_id, p.fraction_code, p.replaces_route_id,
           p.geometry, p.planned_distance_m, p.status, p.created_sim_at,
           p.activated_sim_at, p.closed_sim_at
    FROM wasteoptima.simulation_run AS r
    LEFT JOIN wasteoptima.route AS p ON p.run_id = r.run_id
    WHERE r.run_id = %s
    ORDER BY p.created_sim_at, p.route_id
"""
