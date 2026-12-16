import { createBoundaryLayer, createOperationalLayer, createPlatformLayer, setOperationalFraction } from './gis-map.layers';
import { groupContainers } from './gis-map.operations';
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
      expect(layer.popupEnabled).toBe(true);
      const feature = layer.source.getItemAt(0);
      expect(feature?.geometry).toMatchObject({ longitude: 26.02, latitude: 44.44 });
      expect(feature?.attributes).toEqual({ ...platform, nearest_node_in_scc: 1 });
      expect(layer.fields.find(({ name }) => name === 'routing_node')?.type).toBe('string');
    } finally {
      layer.destroy();
    }
  });

  it('renders a reference name as text and uses gray symbols in operational mode', () => {
    const name = '<img src=x onerror=alert(1)>';
    const layer = createPlatformLayer([{ ...platform, name }], true);
    try {
      expect(layer.renderer).toMatchObject({ symbol: { color: { r: 104, g: 114, b: 124 } } });
      const render = layer.popupTemplate?.content;
      const feature = layer.source.getItemAt(0);
      if (typeof render !== 'function' || !feature) throw new Error('Missing reference popup');
      const content = render({ graphic: feature });
      expect(content).toBeInstanceOf(HTMLElement);
      expect((content as HTMLElement).textContent).toContain(name);
      expect((content as HTMLElement).querySelector('img')).toBeNull();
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

it('reuses the operational feature and changes its renderer and popup with the fraction', () => {
  const row = {
    run_id: 'run', run_platform_id: 'platform', reference_platform_id: null, platform_label: '<b>Platformă</b>',
    longitude: 26.02, latitude: 44.44, fraction_code: 'PLASTIC_METAL', capacity_ml: '10000',
    volume_ml: '0', status: 'available', last_simulated_at: null,
  };
  const data = {
    threshold: 7500,
    platforms: groupContainers([row, { ...row, fraction_code: 'RESIDUAL', volume_ml: '8000' }], 'run'),
  };
  const layer = createOperationalLayer(data, 'all');
  try {
    const feature = layer.source.getItemAt(0);
    if (!feature) throw new Error('Missing operational feature');
    const popup = () => {
      const render = layer.popupTemplate?.content;
      if (typeof render !== 'function') throw new Error('Missing operational popup');
      return render({ graphic: feature }) as HTMLElement;
    };
    expect(layer.source.length).toBe(1);
    expect(feature.attributes).toMatchObject({ fill_all: 'threshold', fill_PLASTIC_METAL: 'low', fill_BIODEGRADABLE: 'unavailable' });
    expect(popup().querySelectorAll('h4')).toHaveLength(2);
    expect(popup().textContent).toContain('<b>Platformă</b>');
    expect(popup().querySelector('b')).toBeNull();

    setOperationalFraction(layer, data, 'PLASTIC_METAL');
    expect(layer.source.getItemAt(0)).toBe(feature);
    expect(layer.renderer).toMatchObject({ field: 'fill_PLASTIC_METAL' });
    expect(popup().querySelector('h4')?.textContent).toBe('Plastic și metal');
    expect(popup().querySelectorAll('h4')).toHaveLength(1);
    expect(popup().textContent).toContain('0 L');
    expect(popup().textContent).toContain('0%');
    expect(popup().textContent).toContain('Indisponibil');

    setOperationalFraction(layer, data, 'BIODEGRADABLE');
    expect(popup().textContent).toContain('Nu există un container pentru fracția selectată');
  } finally {
    layer.destroy();
  }
});
