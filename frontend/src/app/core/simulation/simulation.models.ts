export const FRACTION_LABELS = {
  PLASTIC_METAL: 'Plastic și metal',
  PAPER_CARDBOARD: 'Hârtie și carton',
  BIODEGRADABLE: 'Biodegradabil',
  RESIDUAL: 'Rezidual',
} as const;

export type WasteFraction = keyof typeof FRACTION_LABELS;
export type FractionFilter = 'all' | WasteFraction;
export const FRACTION_OPTIONS: readonly FractionFilter[] = ['all', ...Object.keys(FRACTION_LABELS) as WasteFraction[]];

export interface SimulationRun {
  run_id: string;
  strategy: string;
  status: string;
  created_at: string;
  threshold_basis_points: number;
}

export interface SimulationRunDetail extends SimulationRun {
  scenario_id: string;
  gis_dataset_id: string;
  seed: string;
  state_version: string;
  sim_start_at: string;
  simulated_at: string;
  horizon_ms: string;
  telemetry_interval_ms: number;
  initialized_at: string | null;
  ended_at: string | null;
}

export interface RunContainerRow {
  run_id: string;
  container_id: string;
  run_platform_id: string;
  reference_platform_id: number | null;
  platform_label: string | null;
  longitude: number;
  latitude: number;
  fraction_code: WasteFraction;
  capacity_ml: string | null;
  initial_volume_ml: string;
  volume_ml: string | null;
  excess_generated_ml: string;
  routing_node: string | null;
  status: string | null;
  last_simulated_at: string | null;
}

export const VEHICLE_STATUSES = {
  idle: { label: 'În așteptare', color: '#315f91' },
  travelling: { label: 'În deplasare', color: '#006b74' },
  collecting: { label: 'Colectează', color: '#26733c' },
  unloading: { label: 'Descarcă', color: '#9b4e14' },
  unavailable: { label: 'Indisponibil', color: '#625274' },
} as const;

export interface RunVehicle {
  run_id: string;
  vehicle_id: string;
  logical_key: string;
  fraction_code: WasteFraction;
  longitude: number;
  latitude: number;
  capacity_ml: string;
  load_ml: string;
  distance_travelled_mm: string;
  status: keyof typeof VEHICLE_STATUSES;
  last_simulated_at: string | null;
}

export const ROUTE_STATUS_LABELS = {
  planned: 'Planificat', active: 'Activ', completed: 'Finalizat', cancelled: 'Anulat',
  superseded: 'Înlocuit', failed: 'Eșuat',
} as const;

export const ROUTE_STOP_STATUS_LABELS = {
  planned: 'Planificată', in_progress: 'În desfășurare', done: 'Finalizată', skipped: 'Omisă',
  failed: 'Eșuată', superseded: 'Înlocuită',
} as const;

export interface RouteStop {
  stop_no: number;
  fraction_code: WasteFraction;
  status: keyof typeof ROUTE_STOP_STATUS_LABELS;
  request_id: string | null;
  disposal_point_id: string | null;
  planned_sim_at: string | null;
  container_id: string | null;
  run_platform_id: string | null;
  platform_label?: string | null;
  platform_logical_key?: string | null;
  reference_platform_id?: number | null;
  disposal_point_name?: string | null;
  longitude: number | null;
  latitude: number | null;
  routing_node: string | null;
}

export function hasStopLocation(stop: RouteStop): stop is RouteStop & { longitude: number; latitude: number } {
  return stop.longitude !== null && stop.latitude !== null;
}

export interface RunRoute {
  run_id: string;
  route_id: string;
  vehicle_id: string;
  vehicle_logical_key?: string | null;
  fraction_code: WasteFraction;
  replaces_route_id: string | null;
  geometry: { type: 'LineString'; coordinates: [number, number][] };
  planned_distance_m: number;
  status: keyof typeof ROUTE_STATUS_LABELS;
  created_sim_at: string;
  activated_sim_at: string | null;
  closed_sim_at: string | null;
  stops: RouteStop[];
}

export const OPERATION_STATUS_LABELS = {
  succeeded: 'Reușită',
  failed: 'Eșuată',
  cancelled: 'Anulată',
} as const;

export type OperationStatus = keyof typeof OPERATION_STATUS_LABELS;

export interface CollectionOperation {
  run_id: string;
  operation_id: string;
  route_id: string;
  stop_no: number;
  attempt_no: number;
  fraction_code: WasteFraction;
  vehicle_id: string;
  vehicle_logical_key: string;
  request_id: string | null;
  container_id: string | null;
  run_platform_id: string | null;
  reference_platform_id: number | null;
  platform_logical_key: string | null;
  platform_label: string | null;
  disposal_point_id: string | null;
  disposal_point_name: string | null;
  longitude: number | null;
  latitude: number | null;
  status: OperationStatus;
  actual_volume_ml: string | null;
  started_sim_at: string | null;
  finished_sim_at: string;
  failure_code: string | null;
}
