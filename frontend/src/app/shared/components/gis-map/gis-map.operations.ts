export const FRACTION_LABELS = {
  PLASTIC_METAL: 'Plastic și metal',
  PAPER_CARDBOARD: 'Hârtie și carton',
  BIODEGRADABLE: 'Biodegradabil',
  RESIDUAL: 'Rezidual',
} as const;

export type WasteFraction = keyof typeof FRACTION_LABELS;
export type FractionFilter = 'all' | WasteFraction;
export const FRACTION_OPTIONS: FractionFilter[] = ['all', 'PLASTIC_METAL', 'PAPER_CARDBOARD', 'BIODEGRADABLE', 'RESIDUAL'];

export const FILL_COLORS = {
  unavailable: '#68727c',
  low: '#24834e',
  medium: '#f0ce35',
  threshold: '#e98224',
  full: '#c92d42',
} as const;

export interface SimulationRun {
  run_id: string;
  strategy: string;
  status: string;
  created_at: string;
  threshold_basis_points: number;
}

interface RunContainerRow {
  run_id: string;
  run_platform_id: string;
  reference_platform_id: number | null;
  platform_label: string;
  longitude: number;
  latitude: number;
  fraction_code: WasteFraction;
  capacity_ml: string | null;
  volume_ml: string | null;
  status: string | null;
  last_simulated_at: string | null;
}

export interface RunContainer {
  fraction: WasteFraction;
  capacityMl: bigint | null;
  volumeMl: bigint | null;
  fillBasisPoints: number | null;
  status: string | null;
  simulatedAt: string | null;
}

export interface RunPlatform {
  id: string;
  referenceId: number | null;
  label: string;
  longitude: number;
  latitude: number;
  containers: RunContainer[];
}

export interface RunMapData {
  platforms: RunPlatform[];
  threshold: number;
}

function milliliters(value: unknown): bigint | null {
  return typeof value === 'string' && /^\d+$/.test(value) ? BigInt(value) : null;
}

export function fillBasisPoints(volume: bigint | null, capacity: bigint | null): number | null {
  if (volume === null || capacity === null || capacity <= 0n || volume < 0n || volume > capacity) return null;
  return Number(volume * 10_000n / capacity);
}

export function classifyFill(fill: number | null, threshold: number): keyof typeof FILL_COLORS {
  if (fill === null) return 'unavailable';
  if (fill >= 10_000) return 'full';
  if (fill >= threshold) return 'threshold';
  return fill >= 5_000 ? 'medium' : 'low';
}

export function matchingContainers(platform: RunPlatform, fraction: FractionFilter): RunContainer[] {
  return fraction === 'all' ? platform.containers : platform.containers.filter((container) => container.fraction === fraction);
}

export function platformFill(platform: RunPlatform, fraction: FractionFilter): number | null {
  let max: number | null = null;
  for (const { fillBasisPoints: fill } of matchingContainers(platform, fraction)) {
    if (fill !== null && (max === null || fill > max)) max = fill;
  }
  return max;
}

export function groupContainers(rows: unknown[], runId: string): RunPlatform[] {
  const platforms = new Map<string, RunPlatform>();
  for (const row of rows) {
    const item = row as Partial<RunContainerRow> | null;
    if (!item || item.run_id !== runId || !item.run_platform_id || typeof item.run_platform_id !== 'string'
        || typeof item.platform_label !== 'string' || typeof item.longitude !== 'number'
        || typeof item.latitude !== 'number' || !Number.isFinite(item.longitude) || !Number.isFinite(item.latitude)
        || Math.abs(item.longitude) > 180 || Math.abs(item.latitude) > 90
        || !item.fraction_code || !Object.hasOwn(FRACTION_LABELS, item.fraction_code)) {
      throw new Error('Invalid run container response');
    }

    let platform = platforms.get(item.run_platform_id);
    if (!platform) {
      platform = {
        id: item.run_platform_id, referenceId: item.reference_platform_id ?? null,
        label: item.platform_label, longitude: item.longitude, latitude: item.latitude, containers: [],
      };
      platforms.set(platform.id, platform);
    }
    const capacityMl = milliliters(item.capacity_ml);
    const volumeMl = milliliters(item.volume_ml);
    platform.containers.push({
      fraction: item.fraction_code, capacityMl, volumeMl, fillBasisPoints: fillBasisPoints(volumeMl, capacityMl),
      status: typeof item.status === 'string' ? item.status : null,
      simulatedAt: typeof item.last_simulated_at === 'string' ? item.last_simulated_at : null,
    });
  }
  return [...platforms.values()];
}

export type RunToken = (signal: AbortSignal) => Promise<string>;

export async function fetchRunRows(path: string, signal: AbortSignal, getToken: RunToken): Promise<unknown[]> {
  const token = await getToken(signal);
  signal.throwIfAborted();
  const response = await fetch(`/api/v1/runs${path}`, {
    signal, headers: { Authorization: `Bearer ${token}` }, redirect: 'error',
  });
  if (!response.ok) throw new Error('Simulation API unavailable');
  const body: unknown = await response.json();
  const rows = (body as { data?: unknown } | null)?.data;
  if (!Array.isArray(rows)) throw new Error('Invalid simulation response');
  return rows;
}

export async function fetchRuns(signal: AbortSignal, getToken: RunToken): Promise<SimulationRun[]> {
  const rows = await fetchRunRows('', signal, getToken);
  // T10 returns runs in descending creation order.
  return rows.map((row) => {
    const run = row as Partial<SimulationRun> | null;
    if (!run || typeof run.run_id !== 'string' || !run.run_id || typeof run.strategy !== 'string'
        || typeof run.status !== 'string' || typeof run.created_at !== 'string'
        || typeof run.threshold_basis_points !== 'number' || !Number.isInteger(run.threshold_basis_points)
        || run.threshold_basis_points < 1 || run.threshold_basis_points > 10_000) {
      throw new Error('Invalid simulation run');
    }
    return { ...run } as SimulationRun;
  });
}

export async function fetchRunMap(run: SimulationRun, signal: AbortSignal, getToken: RunToken): Promise<RunMapData> {
  const rows = await fetchRunRows(`/${encodeURIComponent(run.run_id)}/containers`, signal, getToken);
  return { platforms: groupContainers(rows, run.run_id), threshold: run.threshold_basis_points };
}

const localizedNumber = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 2 });
const simulatedTime = new Intl.DateTimeFormat('ro-RO', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'UTC',
});

export function formatFill(basisPoints: number): string {
  return `${localizedNumber.format(basisPoints / 100)}%`;
}

export function formatRunTime(value: string | null): string {
  const timestamp = value ? Date.parse(value) : NaN;
  return Number.isFinite(timestamp) ? `${simulatedTime.format(timestamp)} UTC` : 'Indisponibil';
}

export function runLabel(run: SimulationRun): string {
  const strategy = run.strategy === 'traditional' ? 'Tradițională' : 'Optimizată';
  return `${strategy} · ${formatRunTime(run.created_at)} · ${run.run_id.slice(0, 8)}`;
}
