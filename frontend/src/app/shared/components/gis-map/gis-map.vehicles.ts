import { fetchRunRows, fillBasisPoints, FRACTION_LABELS, FractionFilter, RunToken, WasteFraction } from './gis-map.operations';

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

function isIntegerString(value: unknown): value is string {
  return typeof value === 'string' && /^\d+$/.test(value);
}

function isCoordinate(value: unknown, limit: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && Math.abs(value) <= limit;
}

function isRunVehicle(row: unknown, runId: string): row is RunVehicle {
  const vehicle = row as Partial<RunVehicle> | null;
  return !!vehicle && vehicle.run_id === runId
    && typeof vehicle.vehicle_id === 'string' && !!vehicle.vehicle_id
    && typeof vehicle.logical_key === 'string' && !!vehicle.logical_key
    && typeof vehicle.fraction_code === 'string' && Object.hasOwn(FRACTION_LABELS, vehicle.fraction_code)
    && isCoordinate(vehicle.longitude, 180) && isCoordinate(vehicle.latitude, 90)
    && isIntegerString(vehicle.capacity_ml) && isIntegerString(vehicle.load_ml)
    && isIntegerString(vehicle.distance_travelled_mm)
    && typeof vehicle.status === 'string' && Object.hasOwn(VEHICLE_STATUSES, vehicle.status)
    && (vehicle.last_simulated_at === null || typeof vehicle.last_simulated_at === 'string');
}

export async function fetchRunVehicles(runId: string, signal: AbortSignal, getToken: RunToken): Promise<RunVehicle[]> {
  const rows = await fetchRunRows(`/${encodeURIComponent(runId)}/vehicles`, signal, getToken);
  const ids = new Set<string>();
  return rows.map((row) => {
    if (!isRunVehicle(row, runId) || ids.has(row.vehicle_id)) throw new Error('Invalid run vehicle response');
    ids.add(row.vehicle_id);
    return row;
  });
}

export function matchingVehicles(vehicles: RunVehicle[], fraction: FractionFilter): RunVehicle[] {
  return fraction === 'all' ? vehicles : vehicles.filter((vehicle) => vehicle.fraction_code === fraction);
}

export function vehicleLoadBasisPoints(vehicle: RunVehicle): number | null {
  return fillBasisPoints(BigInt(vehicle.load_ml), BigInt(vehicle.capacity_ml));
}
