export interface CollectionPlatform {
  source_platform_id: number;
  gis_dataset_id: string;
  version_label: string;
  name: string;
  longitude: number;
  latitude: number;
  nearest_node: string;
  routing_node: string;
  nearest_node_in_scc: boolean;
  road_distance_m: number;
  routable_road_distance_m: number;
  routing_node_distance_m: number;
}

function inRange(value: unknown, min: number, max: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}

function isPlatform(row: unknown): row is CollectionPlatform {
  if (!row || typeof row !== 'object') return false;
  const platform = row as Partial<CollectionPlatform>;
  return inRange(platform.source_platform_id, 1, 2_147_483_647) && Number.isInteger(platform.source_platform_id)
    && typeof platform.gis_dataset_id === 'string' && typeof platform.version_label === 'string'
    && typeof platform.name === 'string'
    && inRange(platform.longitude, -180, 180) && inRange(platform.latitude, -90, 90)
    && typeof platform.nearest_node === 'string' && typeof platform.routing_node === 'string'
    && typeof platform.nearest_node_in_scc === 'boolean'
    && inRange(platform.road_distance_m, 0, Number.MAX_VALUE)
    && inRange(platform.routable_road_distance_m, 0, Number.MAX_VALUE)
    && inRange(platform.routing_node_distance_m, 0, Number.MAX_VALUE);
}

export function mapPlatformResponse(response: unknown): CollectionPlatform[] {
  const rows = (response as { data?: unknown } | null)?.data;
  if (!Array.isArray(rows)) throw new Error('Invalid collection platform response');

  const ids = new Set<number>();
  return rows.map((row: unknown) => {
    if (!isPlatform(row) || ids.has(row.source_platform_id)) {
      throw new Error('Invalid collection platform or duplicate object ID');
    }
    ids.add(row.source_platform_id);
    return row;
  });
}

export async function fetchPlatforms(signal: AbortSignal): Promise<CollectionPlatform[]> {
  const response = await fetch('/api/v1/gis/platforms', { signal });
  if (!response.ok) throw new Error('Collection platform API unavailable');
  return mapPlatformResponse(await response.json());
}
