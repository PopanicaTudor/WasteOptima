export const runId = '00000000-0000-4000-8000-000000000001';
export const otherRunId = '00000000-0000-4000-8000-000000000002';
export const platformId = '00000000-0000-4000-8000-000000000003';
export const containerId = '00000000-0000-4000-8000-000000000004';
export const vehicleId = '00000000-0000-4000-8000-000000000005';
export const start = '2026-01-01T10:00:00Z';
export const strategy = 'traditional';
export const largeVersion = '9007199254740993';

export function wireProjection(version = largeVersion, fill = 10_000, id = runId) {
  const amount = String(fill * 100);
  const timestamp = '2026-01-01T10:00:05.123456Z';
  const container = {
    run_id: id, container_id: containerId, run_platform_id: platformId, fraction_code: 'RESIDUAL',
    latitude: 44.44, longitude: 26.02, capacity_ml: '1000000', initial_volume_ml: '0', volume_ml: amount,
    excess_generated_ml: '0', status: 'available', fill_basis_points: fill, threshold_reached: fill >= 8000,
    last_simulated_at: timestamp, platform_label: 'Platformă de test',
  };
  const alert = {
    type: 'fill_threshold', container_id: containerId, run_platform_id: platformId, fraction_code: 'RESIDUAL',
    capacity_ml: container.capacity_ml, volume_ml: amount, fill_basis_points: fill, threshold_basis_points: 8000,
    last_simulated_at: timestamp,
  };
  return {
    schema_version: 1, run_id: id, scenario_id: runId, gis_dataset_id: platformId, strategy, status: 'running',
    state_version: version, seed: '-9007199254740993', horizon_ms: '10000', threshold_basis_points: 8000,
    telemetry_interval_ms: 5000, sim_start_at: start, simulated_time: timestamp, created_at: start, initialized_at: start,
    containers: { [containerId]: container },
    vehicles: { [vehicleId]: {
      run_id: id, vehicle_id: vehicleId, logical_key: 'vehicle-1', fraction_code: 'RESIDUAL', latitude: 44.44,
      longitude: 26.02, capacity_ml: '9007199254740993000', initial_load_ml: '0', load_ml: '0', initial_node: '2',
      distance_travelled_mm: '987654321098765432', status: 'idle', load_basis_points: 0,
    } },
    active_alerts: fill >= 8000 ? { [containerId]: alert } : undefined,
    live_metrics: {
      container_count: 1, vehicle_count: 1, active_alert_count: fill >= 8000 ? 1 : 0,
      full_container_count: fill === 10_000 ? 1 : 0, waste_volume_ml: amount, excess_generated_ml: '0',
      vehicle_load_ml: '0', distance_travelled_mm: '987654321098765432',
    },
  };
}
