import type { RunRoute } from '../../../core/simulation/simulation.models';

export function sampleRoute(runId: string, routeId = 'route-1'): RunRoute {
  return {
    run_id: runId, route_id: routeId, vehicle_id: 'vehicle-1', vehicle_logical_key: 'Vehicul 1',
    fraction_code: 'RESIDUAL', replaces_route_id: null, status: 'planned', planned_distance_m: 1234.5,
    geometry: { type: 'LineString', coordinates: [[26.011234567890123, 44.4], [26.02, 44.41239], [26.03, 44.42]] },
    created_sim_at: '2026-01-02T00:00:00Z', activated_sim_at: null, closed_sim_at: null,
    stops: [
      { stop_no: 1, fraction_code: 'RESIDUAL', status: 'planned', request_id: 'request-1', disposal_point_id: null,
        planned_sim_at: null, container_id: 'container-1', run_platform_id: 'platform-1', platform_label: '<b>Platforma 1</b>',
        reference_platform_id: 17, longitude: 26.02, latitude: 44.41239, routing_node: '1' },
      { stop_no: 3, fraction_code: 'RESIDUAL', status: 'done', request_id: null, disposal_point_id: 'disposal-1',
        disposal_point_name: 'Stație de transfer', planned_sim_at: '2026-01-02T00:05:00Z', container_id: null,
        run_platform_id: null, longitude: 26.03, latitude: 44.42, routing_node: null },
      { stop_no: 4, fraction_code: 'RESIDUAL', status: 'planned', request_id: null, disposal_point_id: 'disposal-2',
        planned_sim_at: null, container_id: null, run_platform_id: null, longitude: null, latitude: null, routing_node: null },
    ],
  };
}
