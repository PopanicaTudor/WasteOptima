GRANT SELECT (run_id, operation_id, route_id, stop_no, attempt_no, status, actual_volume_ml, started_sim_at,
              finished_sim_at, failure_code) ON wasteoptima.collection_operation TO wasteoptima_app;
GRANT SELECT (run_id, disposal_point_id, name, longitude, latitude) ON wasteoptima.disposal_point TO wasteoptima_app;
