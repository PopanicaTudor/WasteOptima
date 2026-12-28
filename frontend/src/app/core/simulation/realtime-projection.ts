import { FRACTION_LABELS, RunContainerRow, RunVehicle, SimulationRunDetail, VEHICLE_STATUSES, WasteFraction } from './simulation.models';

export const RUN_STATUS_LABELS = {
  draft: 'Ciornă', initialized: 'Inițializată', running: 'În desfășurare', paused: 'În pauză',
  completed: 'Finalizată', stopped: 'Oprită', failed: 'Eșuată',
} as const;

type Row = Record<string, unknown>;
type Container = RunContainerRow & {
  capacity_ml: string;
  volume_ml: string;
  fill_basis_points: number;
  threshold_reached: boolean;
};
type Vehicle = RunVehicle & { initial_load_ml: string; initial_node: string; load_basis_points: number };

export interface ThresholdAlert {
  type: 'fill_threshold';
  container_id: string;
  run_platform_id: string;
  fraction_code: WasteFraction;
  volume_ml: string;
  capacity_ml: string;
  fill_basis_points: number;
  threshold_basis_points: number;
  last_simulated_at: string | null;
}

export interface LiveMetrics {
  container_count: number;
  vehicle_count: number;
  active_alert_count: number;
  full_container_count: number;
  waste_volume_ml: string;
  excess_generated_ml: string;
  vehicle_load_ml: string;
  distance_travelled_mm: string;
}

export interface RealtimeProjection {
  run: SimulationRunDetail;
  containers: Container[];
  vehicles: Vehicle[];
  alerts: ThresholdAlert[];
  metrics: LiveMetrics;
}

const MAX_BIGINT = 9_223_372_036_854_775_807n;
export const isRunUuid = (value: unknown): value is string => typeof value === 'string'
  && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(value);
const text = (value: unknown) => typeof value === 'string';
const utc = (value: unknown) => text(value) && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(value)
  && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 19) === value.slice(0, 19);
const integer = (value: unknown, min: number, max = Number.MAX_SAFE_INTEGER) =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= min && value <= max;
const nonnegativeBigint = (value: unknown) => text(value) && /^(?:0|[1-9]\d{0,18})$/.test(value) && BigInt(value) <= MAX_BIGINT;
const fraction = (value: unknown) => text(value) && Object.hasOwn(FRACTION_LABELS, value);
const nullable = (value: unknown, check: (value: unknown) => boolean) => value == null || check(value);

function requireValid(condition: unknown): asserts condition {
  if (!condition) throw new Error('Invalid real-time simulation projection');
}

function object(value: unknown): Row {
  requireValid(typeof value === 'object' && value !== null && !Array.isArray(value));
  return value as Row;
}

function entries(value: unknown): [string, Row][] {
  // Firebase drops empty objects and null leaf values.
  return value == null ? [] : Object.entries(object(value)).sort(([a], [b]) => a.localeCompare(b))
    .map(([key, row]) => [key, object(row)]);
}

function parseRun(data: Row, runId: string): SimulationRunDetail {
  const seed = data['seed'];
  requireValid(data['schema_version'] === 1 && data['run_id'] === runId && isRunUuid(runId)
    && isRunUuid(data['scenario_id']) && isRunUuid(data['gis_dataset_id'])
    && (data['strategy'] === 'traditional' || data['strategy'] === 'optimized')
    && text(data['status']) && Object.hasOwn(RUN_STATUS_LABELS, data['status'])
    && utc(data['simulated_time']) && utc(data['sim_start_at']) && utc(data['created_at'])
    && nullable(data['initialized_at'], utc) && nullable(data['ended_at'], utc)
    && nonnegativeBigint(data['state_version']) && nonnegativeBigint(data['horizon_ms']) && data['horizon_ms'] !== '0'
    && integer(data['telemetry_interval_ms'], 1, 2_147_483_647) && integer(data['threshold_basis_points'], 1, 10_000)
    && text(seed) && /^(?:0|-?[1-9]\d{0,18})$/.test(seed) && BigInt(seed) >= -MAX_BIGINT - 1n && BigInt(seed) <= MAX_BIGINT);
  return {
    run_id: runId, scenario_id: data['scenario_id'], gis_dataset_id: data['gis_dataset_id'], strategy: data['strategy'],
    status: data['status'], seed, simulated_at: data['simulated_time'], sim_start_at: data['sim_start_at'],
    created_at: data['created_at'], initialized_at: data['initialized_at'] ?? null, ended_at: data['ended_at'] ?? null,
    state_version: data['state_version'], horizon_ms: data['horizon_ms'], telemetry_interval_ms: data['telemetry_interval_ms'],
    threshold_basis_points: data['threshold_basis_points'],
  } as SimulationRunDetail;
}

function readEntity(row: Row, runId: string): void {
  const lon = row['longitude'];
  const lat = row['latitude'];
  requireValid(row['run_id'] === runId && fraction(row['fraction_code']) && nullable(row['last_simulated_at'], utc)
    && typeof lon === 'number' && lon >= -180 && lon <= 180 && typeof lat === 'number' && lat >= -90 && lat <= 90);
}

function checkRatio(row: Row, amount: string, initial: string, basisPoints: string): void {
  const capacity = row['capacity_ml'];
  const current = row[amount];
  const starting = row[initial];
  requireValid(nonnegativeBigint(capacity) && capacity !== '0' && nonnegativeBigint(current) && nonnegativeBigint(starting)
    && BigInt(current as string) <= BigInt(capacity as string) && BigInt(starting as string) <= BigInt(capacity as string)
    && row[basisPoints] === Number(BigInt(current as string) * 10_000n / BigInt(capacity as string)));
}

function parseContainers(input: unknown, run: SimulationRunDetail): Container[] {
  const platforms = new Map<string, { location: string; fractions: Set<unknown> }>();
  return entries(input).map(([id, row]) => {
    readEntity(row, run.run_id);
    const platformId = row['run_platform_id'];
    requireValid(isRunUuid(id) && row['container_id'] === id && isRunUuid(platformId)
      && nullable(row['platform_label'], text) && nullable(row['reference_platform_id'], (v) => integer(v, 1, 2_147_483_647))
      && nullable(row['routing_node'], (v) => nonnegativeBigint(v) && v !== '0') && nonnegativeBigint(row['excess_generated_ml'])
      && (row['status'] === 'available' || row['status'] === 'out_of_service'));
    checkRatio(row, 'volume_ml', 'initial_volume_ml', 'fill_basis_points');
    requireValid(row['threshold_reached'] === ((row['fill_basis_points'] as number) >= run.threshold_basis_points));
    const location = JSON.stringify([row['longitude'], row['latitude'], row['platform_label'], row['reference_platform_id'], row['routing_node']]);
    const platform = platforms.get(platformId) ?? { location, fractions: new Set() };
    requireValid(platform.location === location && !platform.fractions.has(row['fraction_code']));
    platform.fractions.add(row['fraction_code']);
    platforms.set(platformId, platform);
    return { ...row, platform_label: row['platform_label'] ?? null, reference_platform_id: row['reference_platform_id'] ?? null,
      routing_node: row['routing_node'] ?? null, last_simulated_at: row['last_simulated_at'] ?? null } as Container;
  });
}

function parseVehicles(input: unknown, runId: string): Vehicle[] {
  return entries(input).map(([id, row]) => {
    readEntity(row, runId);
    requireValid(isRunUuid(id) && row['vehicle_id'] === id && text(row['logical_key']) && row['logical_key'].trim()
      && text(row['status']) && Object.hasOwn(VEHICLE_STATUSES, row['status'])
      && nonnegativeBigint(row['distance_travelled_mm']) && nonnegativeBigint(row['initial_node']) && row['initial_node'] !== '0');
    checkRatio(row, 'load_ml', 'initial_load_ml', 'load_basis_points');
    return { ...row, last_simulated_at: row['last_simulated_at'] ?? null } as Vehicle;
  });
}

function parseAlerts(input: unknown, containers: Container[], threshold: number): ThresholdAlert[] {
  const byId = new Map(containers.filter((item) => item.threshold_reached).map((item) => [item.container_id, item]));
  const rows = entries(input);
  requireValid(rows.length === byId.size);
  return rows.map(([id, row]) => {
    const container = byId.get(id);
    requireValid(container && row['type'] === 'fill_threshold' && row['container_id'] === id
      && row['threshold_basis_points'] === threshold && (row['last_simulated_at'] ?? null) === container.last_simulated_at
      && (['run_platform_id', 'fraction_code', 'capacity_ml', 'volume_ml', 'fill_basis_points'] as const)
        .every((key) => row[key] === container[key]));
    return { ...row, last_simulated_at: container.last_simulated_at } as ThresholdAlert;
  });
}

function sum<T>(rows: T[], field: (row: T) => string): string {
  return rows.reduce((total, row) => total + BigInt(field(row)), 0n).toString();
}

export function parseProjection(value: unknown, runId: string): RealtimeProjection | null {
  if (value === null) return null;
  const data = object(value);
  const run = parseRun(data, runId);
  const containers = parseContainers(data['containers'], run);
  const vehicles = parseVehicles(data['vehicles'], runId);
  const alerts = parseAlerts(data['active_alerts'], containers, run.threshold_basis_points);
  const metrics: LiveMetrics = {
    container_count: containers.length, vehicle_count: vehicles.length, active_alert_count: alerts.length,
    full_container_count: containers.filter((item) => item.fill_basis_points === 10_000).length,
    waste_volume_ml: sum(containers, (item) => item.volume_ml), excess_generated_ml: sum(containers, (item) => item.excess_generated_ml),
    vehicle_load_ml: sum(vehicles, (item) => item.load_ml), distance_travelled_mm: sum(vehicles, (item) => item.distance_travelled_mm),
  };
  const received = object(data['live_metrics']);
  requireValid(Object.entries(metrics).every(([key, value]) => received[key] === value));
  return { run, containers, vehicles, alerts, metrics };
}

export function projectionSignature(projection: RealtimeProjection): string {
  return JSON.stringify(projection, (_key, value: unknown) => value !== null && typeof value === 'object' && !Array.isArray(value)
    ? Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b))) : value);
}
