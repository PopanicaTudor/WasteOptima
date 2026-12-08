export type MapCenter = [longitude: number, latitude: number];

export const SECTOR_6_FALLBACK: MapCenter = [26.020, 44.443];
export const SECTOR_6_ZOOM = 13;

export function centerFromBoundary(data: unknown): MapCenter {
  const bounds = (data as { bounds?: unknown } | null)?.bounds;
  if (!Array.isArray(bounds) || bounds.length !== 4 || !bounds.every(Number.isFinite)) {
    return SECTOR_6_FALLBACK;
  }
  const [west, south, east, north] = bounds;
  if (west < 25.8 || east > 26.3 || south < 44.25 || north > 44.65 || west >= east || south >= north) {
    return SECTOR_6_FALLBACK;
  }
  return [(west + east) / 2, (south + north) / 2];
}

export async function loadMapCenter(baseUrl: string, localAssets: boolean, signal: AbortSignal): Promise<MapCenter> {
  if (localAssets) {
    try {
      const response = await fetch(new URL('gis-local/sector6-view.json', baseUrl), {
        signal: AbortSignal.any([signal, AbortSignal.timeout(2000)]),
      });
      if (response.ok && response.headers.get('content-type')?.includes('application/json')) {
        return centerFromBoundary(await response.json());
      }
    } catch {
      // Local GIS assets are optional.
    }
  }
  return SECTOR_6_FALLBACK;
}
