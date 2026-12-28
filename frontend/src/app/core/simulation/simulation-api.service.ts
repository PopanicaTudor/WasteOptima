import { computed, inject, Injectable } from '@angular/core';
import { FirebaseService } from '../firebase/firebase.service';
import {
  CollectionOperation, FRACTION_LABELS, OPERATION_STATUS_LABELS, ROUTE_STATUS_LABELS, ROUTE_STOP_STATUS_LABELS, RouteStop, RunContainerRow,
  RunRoute, RunVehicle, SimulationRun, SimulationRunDetail, VEHICLE_STATUSES,
} from './simulation.models';

type Row = Record<string, unknown>;
type RunResource = 'containers' | 'vehicles' | 'routes' | 'operations';

const isRow = (value: unknown): value is Row => typeof value === 'object' && value !== null && !Array.isArray(value);
const isText = (value: unknown): value is string => typeof value === 'string';
const isId = (value: unknown) => isText(value) && value.length > 0;
const isInteger = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
const isDecimal = (value: unknown) => isText(value) && /^\d+$/.test(value);
const isUtc = (value: unknown) => isText(value) && value.endsWith('Z') && Number.isFinite(Date.parse(value));
const nullable = (value: unknown, check: (value: unknown) => boolean) => value === null || check(value);
const inRange = (value: unknown, min: number, max: number) => typeof value === 'number' && value >= min && value <= max;
const isLongitude = (value: unknown) => inRange(value, -180, 180);
const isLatitude = (value: unknown) => inRange(value, -90, 90);
const isFraction = (value: unknown) => isText(value) && Object.hasOwn(FRACTION_LABELS, value);

function isRun(row: unknown): row is SimulationRun {
  return isRow(row) && isId(row['run_id']) && isText(row['strategy']) && isText(row['status'])
    && isUtc(row['created_at']) && isInteger(row['threshold_basis_points']) && inRange(row['threshold_basis_points'], 1, 10_000);
}

function isRunDetail(row: unknown): row is SimulationRunDetail {
  return isRow(row) && isId(row['scenario_id']) && isId(row['gis_dataset_id']) && isInteger(row['telemetry_interval_ms'])
    && isText(row['seed']) && /^-?\d+$/.test(row['seed']) && isDecimal(row['state_version']) && isDecimal(row['horizon_ms'])
    && isUtc(row['sim_start_at']) && isUtc(row['simulated_at']) && nullable(row['initialized_at'], isUtc)
    && nullable(row['ended_at'], isUtc) && isRun(row);
}

function isContainer(row: unknown): row is RunContainerRow {
  return isRow(row) && isId(row['run_id']) && isId(row['container_id']) && isId(row['run_platform_id'])
    && isFraction(row['fraction_code']) && isLongitude(row['longitude']) && isLatitude(row['latitude'])
    && nullable(row['platform_label'], isText) && nullable(row['reference_platform_id'], isInteger)
    && nullable(row['routing_node'], isDecimal) && nullable(row['capacity_ml'], isDecimal) && nullable(row['volume_ml'], isDecimal)
    && isDecimal(row['initial_volume_ml']) && isDecimal(row['excess_generated_ml']) && nullable(row['status'], isText)
    && nullable(row['last_simulated_at'], isUtc);
}

function isVehicle(row: unknown): row is RunVehicle {
  return isRow(row) && isId(row['run_id']) && isId(row['vehicle_id']) && isId(row['logical_key'])
    && isFraction(row['fraction_code']) && isLongitude(row['longitude']) && isLatitude(row['latitude'])
    && isDecimal(row['capacity_ml']) && isDecimal(row['load_ml']) && isDecimal(row['distance_travelled_mm'])
    && isText(row['status']) && Object.hasOwn(VEHICLE_STATUSES, row['status']) && nullable(row['last_simulated_at'], isUtc);
}

function isStop(row: unknown): row is RouteStop {
  return isRow(row) && isInteger(row['stop_no']) && isFraction(row['fraction_code'])
    && isText(row['status']) && Object.hasOwn(ROUTE_STOP_STATUS_LABELS, row['status'])
    && nullable(row['request_id'], isId) && nullable(row['disposal_point_id'], isId) && nullable(row['planned_sim_at'], isUtc)
    && nullable(row['container_id'], isId) && nullable(row['run_platform_id'], isId) && nullable(row['routing_node'], isDecimal)
    && nullable(row['longitude'], isLongitude) && nullable(row['latitude'], isLatitude)
    && nullable(row['platform_label'] ?? null, isText) && nullable(row['platform_logical_key'] ?? null, isText)
    && nullable(row['disposal_point_name'] ?? null, isText) && nullable(row['reference_platform_id'] ?? null, isInteger);
}

function isRoute(row: unknown): row is RunRoute {
  if (!isRow(row)) return false;
  const geometry = row['geometry'];
  return isId(row['run_id']) && isId(row['route_id']) && isId(row['vehicle_id']) && isFraction(row['fraction_code'])
    && nullable(row['replaces_route_id'], isId) && inRange(row['planned_distance_m'], 0, Number.MAX_VALUE)
    && nullable(row['vehicle_logical_key'] ?? null, isText)
    && isText(row['status']) && Object.hasOwn(ROUTE_STATUS_LABELS, row['status'])
    && isUtc(row['created_sim_at']) && nullable(row['activated_sim_at'], isUtc) && nullable(row['closed_sim_at'], isUtc)
    && Array.isArray(row['stops']) && row['stops'].every(isStop)
    && row['stops'].every((stop: RouteStop, index: number, stops: RouteStop[]) =>
      stop.fraction_code === row['fraction_code'] && (index === 0 || stops[index - 1].stop_no < stop.stop_no))
    && isRow(geometry) && geometry['type'] === 'LineString' && Array.isArray(geometry['coordinates'])
    && geometry['coordinates'].length >= 2 && geometry['coordinates'].every((point) =>
      Array.isArray(point) && point.length === 2 && isLongitude(point[0]) && isLatitude(point[1]));
}

function isOperation(row: unknown): row is CollectionOperation {
  return isRow(row) && isId(row['run_id']) && isId(row['operation_id']) && isId(row['route_id'])
    && isId(row['vehicle_id']) && isText(row['vehicle_logical_key']) && isFraction(row['fraction_code'])
    && isInteger(row['stop_no']) && isInteger(row['attempt_no']) && nullable(row['reference_platform_id'], isInteger)
    && ['request_id', 'container_id', 'run_platform_id', 'disposal_point_id'].every((id) => nullable(row[id], isId))
    && ['platform_logical_key', 'platform_label', 'disposal_point_name', 'failure_code'].every((key) => nullable(row[key], isText))
    && nullable(row['longitude'], isLongitude) && nullable(row['latitude'], isLatitude)
    && isText(row['status']) && Object.hasOwn(OPERATION_STATUS_LABELS, row['status'])
    && nullable(row['actual_volume_ml'], isDecimal) && nullable(row['started_sim_at'], isUtc) && isUtc(row['finished_sim_at']);
}

@Injectable({ providedIn: 'root' })
export class SimulationApi {
  private readonly firebase = inject(FirebaseService);
  readonly authorization = computed(() => {
    const state = this.firebase.sessionState();
    return state.status === 'authenticated' && (state.role === 'operator' || state.role === 'analyst') ? state : null;
  }, { equal: (previous, next) => previous?.user === next?.user && previous?.role === next?.role });

  async runs(signal: AbortSignal): Promise<SimulationRun[]> {
    return this.list(await this.read('', signal), isRun, 'run_id');
  }

  async run(runId: string, signal: AbortSignal): Promise<SimulationRunDetail> {
    const data = await this.read(this.runPath(runId), signal);
    if (!isRunDetail(data) || data.run_id !== runId) throw new Error('Invalid simulation response');
    return data;
  }

  async containers(runId: string, signal: AbortSignal): Promise<RunContainerRow[]> {
    return this.list(await this.read(this.runPath(runId, 'containers'), signal), isContainer, 'container_id', runId);
  }

  async vehicles(runId: string, signal: AbortSignal): Promise<RunVehicle[]> {
    return this.list(await this.read(this.runPath(runId, 'vehicles'), signal), isVehicle, 'vehicle_id', runId);
  }

  async routes(runId: string, signal: AbortSignal): Promise<RunRoute[]> {
    return this.list(await this.read(this.runPath(runId, 'routes'), signal), isRoute, 'route_id', runId);
  }

  async operations(runId: string, signal: AbortSignal): Promise<CollectionOperation[]> {
    return this.list(await this.read(this.runPath(runId, 'operations'), signal), isOperation, 'operation_id', runId);
  }

  private runPath(runId: string, resource?: RunResource): string {
    if (!/^[a-zA-Z0-9-]+$/.test(runId)) throw new Error('Invalid run identifier');
    return `/${runId}${resource ? '/' + resource : ''}`;
  }

  private async read(path: string, signal: AbortSignal): Promise<unknown> {
    const authorization = this.authorization();
    if (!authorization) throw new Error('Simulation authorization required');
    const check = () => {
      signal.throwIfAborted();
      if (this.authorization() !== authorization) throw new Error('Simulation authorization changed');
    };
    check();
    const token = await this.firebase.getIdToken(signal);
    check();
    const response = await fetch(`/api/v1/runs${path}`, {
      signal, headers: { Authorization: `Bearer ${token}` }, redirect: 'error', mode: 'same-origin',
    });
    check();
    if (!response.ok) throw new Error('Simulation API unavailable');
    const body: unknown = await response.json();
    check();
    if (!isRow(body) || !Object.hasOwn(body, 'data')) throw new Error('Invalid simulation response');
    return body['data'];
  }

  private list<T extends { run_id: string }>(data: unknown, valid: (row: unknown) => row is T,
      id: keyof T, runId?: string): T[] {
    if (!Array.isArray(data)) throw new Error('Invalid simulation response');
    const ids = new Set<T[keyof T]>();
    return data.map((row: unknown) => {
      if (!valid(row) || (runId !== undefined && row.run_id !== runId) || ids.has(row[id])) {
        throw new Error('Invalid simulation response');
      }
      ids.add(row[id]);
      return row;
    });
  }
}
