import { FRACTION_LABELS, FractionFilter, RunContainerRow, WasteFraction } from '../../../core/simulation/simulation.models';

export const FILL_COLORS = {
  unavailable: '#68727c',
  low: '#24834e',
  medium: '#f0ce35',
  threshold: '#e98224',
  full: '#c92d42',
} as const;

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
        || (item.platform_label !== null && typeof item.platform_label !== 'string') || typeof item.longitude !== 'number'
        || typeof item.latitude !== 'number' || !Number.isFinite(item.longitude) || !Number.isFinite(item.latitude)
        || Math.abs(item.longitude) > 180 || Math.abs(item.latitude) > 90
        || !item.fraction_code || !Object.hasOwn(FRACTION_LABELS, item.fraction_code)) {
      throw new Error('Invalid run container response');
    }

    let platform = platforms.get(item.run_platform_id);
    if (!platform) {
      platform = {
        id: item.run_platform_id, referenceId: item.reference_platform_id ?? null,
        label: item.platform_label ?? 'Platformă', longitude: item.longitude, latitude: item.latitude, containers: [],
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

const localizedNumber = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 2 });

export function formatFill(basisPoints: number): string {
  return `${localizedNumber.format(basisPoints / 100)}%`;
}
