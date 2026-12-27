GRANT SELECT ON wasteoptima.collection_request, wasteoptima.route_stop TO wasteoptima_app;

GRANT INSERT (run_id, request_id, container_id, fraction_code, request_type, priority, created_sim_at, updated_sim_at)
    ON wasteoptima.collection_request TO wasteoptima_app;
GRANT UPDATE (status, updated_sim_at) ON wasteoptima.collection_request TO wasteoptima_app;
GRANT INSERT (run_id, route_id, vehicle_id, fraction_code, geometry, planned_distance_m, created_sim_at)
    ON wasteoptima.route TO wasteoptima_app;
GRANT INSERT (run_id, route_id, stop_no, fraction_code, request_id)
    ON wasteoptima.route_stop TO wasteoptima_app;
