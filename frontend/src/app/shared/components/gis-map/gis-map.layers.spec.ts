import { createBoundaryLayer, createPlatformLayer } from './gis-map.layers';
import { fetchPlatforms, mapPlatformResponse } from './gis-map.platforms';

const platform = {
  source_platform_id: 17,
  gis_dataset_id: '00000000-0000-4000-8000-000000000001',
  version_label: 'test-release',
  name: 'Platformă de test',
  longitude: 26.02,
  latitude: 44.44,
  nearest_node: '9007199254740993',
  routing_node: '9007199254740994',
  nearest_node_in_scc: true,
  road_distance_m: 2,
  routable_road_distance_m: 3,
  routing_node_distance_m: 4,
};

describe('reference platform API', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('reads the T10 response without rounding coordinates or large node IDs', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: [platform] })));
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    expect(await fetchPlatforms(signal)).toEqual([platform]);
    expect(fetch).toHaveBeenCalledWith('/api/v1/gis/platforms', { signal });
  });

  it('distinguishes an empty collection from invalid responses', () => {
    expect(mapPlatformResponse({ data: [] })).toEqual([]);
    expect(() => mapPlatformResponse({})).toThrow();
    expect(() => mapPlatformResponse({ data: [platform, platform] })).toThrow();
    expect(() => mapPlatformResponse({ data: [{ ...platform, latitude: 91 }] })).toThrow();
    expect(() => mapPlatformResponse({ data: [{ ...platform, routing_node: 9007199254740994 }] })).toThrow();
  });

  it('reports an unsuccessful API request', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 503 })));
    await expect(fetchPlatforms(new AbortController().signal)).rejects.toThrow('API unavailable');
  });
});

describe('reference layers', () => {
  it('builds a WGS84 FeatureLayer with the source ID and filter attributes', () => {
    const layer = createPlatformLayer([platform]);
    try {
      expect(layer.objectIdField).toBe('source_platform_id');
      expect(layer.geometryType).toBe('point');
      expect(layer.spatialReference.wkid).toBe(4326);
      expect(layer.popupEnabled).toBe(false);
      const feature = layer.source.getItemAt(0);
      expect(feature?.geometry).toMatchObject({ longitude: 26.02, latitude: 44.44 });
      expect(feature?.attributes).toEqual({ ...platform, nearest_node_in_scc: 1 });
      expect(layer.fields.find(({ name }) => name === 'routing_node')?.type).toBe('string');
    } finally {
      layer.destroy();
    }
  });

  it('uses the prepared GeoJSON as a polygon with a visible outline', () => {
    const url = 'http://localhost/gis-local/sector6_boundary.geojson';
    const layer = createBoundaryLayer(url);
    try {
      expect(layer.url).toBe(url);
      expect(layer.geometryType).toBe('polygon');
      expect(layer.popupEnabled).toBe(false);
      expect(layer.renderer).toMatchObject({ type: 'simple', symbol: { type: 'simple-fill', outline: { width: 2 } } });
    } finally {
      layer.destroy();
    }
  });
});
