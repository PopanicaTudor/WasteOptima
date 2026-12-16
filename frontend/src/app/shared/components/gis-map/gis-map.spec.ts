import { TestBed } from '@angular/core/testing';
import { centerFromBoundary, loadMapCenter, SECTOR_6_FALLBACK } from './gis-map.config';
import { GisMap, GIS_MAP_LOADER } from './gis-map';

describe('GIS map configuration', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('uses the midpoint of the prepared Sector 6 polygon bounds', () => {
    const [longitude, latitude] = centerFromBoundary({ bounds: [25.966674, 44.406118, 26.073307, 44.479676] });
    expect(longitude).toBeCloseTo(26.019991, 5);
    expect(latitude).toBeCloseTo(44.442897, 5);
  });

  it('falls back when the optional data is invalid or absent', async () => {
    expect(centerFromBoundary({ bounds: [44.4, 25.9, 44.5, 26.1] })).toEqual(SECTOR_6_FALLBACK);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    expect(await loadMapCenter('http://localhost/', true, new AbortController().signal))
      .toEqual(SECTOR_6_FALLBACK);
  });

  it('uses the fallback in production without requesting local resources', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    expect(await loadMapCenter('http://localhost/', false, new AbortController().signal))
      .toEqual(SECTOR_6_FALLBACK);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('GisMap', () => {
  const initialize = vi.fn();
  const layers = { addBoundary: vi.fn(), addPlatforms: vi.fn() };
  const fetchReference = vi.fn();
  beforeEach(() => {
    layers.addBoundary.mockReset().mockResolvedValue(undefined);
    layers.addPlatforms.mockReset().mockResolvedValue(undefined);
    fetchReference.mockReset().mockResolvedValue(Response.json({ data: [] }));
    initialize.mockReset().mockResolvedValue(layers);
    vi.stubGlobal('fetch', (url: string | URL) =>
      url === '/api/v1/gis/platforms' ? fetchReference() : Promise.resolve(new Response(null, { status: 404 })),
    );
    TestBed.configureTestingModule({
      imports: [GisMap],
      providers: [{ provide: GIS_MAP_LOADER, useValue: initialize }],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('shows loading and then presents the map, zoom controls and attribution', async () => {
    let finish!: (value: typeof layers) => void;
    initialize.mockReturnValue(new Promise<typeof layers>((resolve) => { finish = resolve; }));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    expect(content.querySelector('.map-message')?.textContent).toContain('Se încarcă');
    expect(initialize.mock.calls[0][1]).toEqual(SECTOR_6_FALLBACK);

    finish(layers);
    await vi.waitFor(() => expect(content.querySelector('.map-message')).toBeNull());
    await vi.waitFor(() => expect(content.querySelector('.map-layer-status')?.textContent).toContain('0 platforme'));
    expect(layers.addPlatforms).not.toHaveBeenCalled();
    expect(content.querySelector('arcgis-map arcgis-zoom')).not.toBeNull();
    expect(content.querySelector('.map-credit a')?.getAttribute('href'))
      .toBe('https://www.openstreetmap.org/copyright');
  });

  it('shows the count and municipal attribution after the platform layer is loaded', async () => {
    const platform = {
      source_platform_id: 17, gis_dataset_id: 'release-id', version_label: 'release', name: 'Platformă',
      longitude: 26.02, latitude: 44.44, nearest_node: '1', routing_node: '1', nearest_node_in_scc: true,
      road_distance_m: 1, routable_road_distance_m: 1, routing_node_distance_m: 2,
    };
    fetchReference.mockResolvedValue(Response.json({ data: [platform] }));
    let finish!: () => void;
    layers.addPlatforms.mockReturnValue(new Promise<void>((resolve) => { finish = resolve; }));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => {
      expect(layers.addBoundary).toHaveBeenCalledWith(expect.stringContaining('/gis-local/sector6_boundary.geojson'), expect.anything());
      expect(layers.addPlatforms).toHaveBeenCalledWith([platform], expect.anything());
      expect(content.querySelector('.map-layer-status')?.textContent).toContain('Se încarcă platformele');
    });

    finish();
    await vi.waitFor(() => {
      expect(content.querySelector('.map-layer-status')?.textContent).toContain('Platforme de referință încărcate: 1');
      expect(content.querySelector('.map-credit')?.textContent).toContain('Primăria Sectorului 6');
    });
  });

  it('keeps the basemap and controls available when the API and boundary fail', async () => {
    fetchReference.mockResolvedValue(new Response(null, { status: 503 }));
    layers.addBoundary.mockRejectedValue(new Error('Boundary unavailable'));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => {
      expect(content.textContent).toContain('Platformele de referință nu s-au putut încărca');
      expect(content.textContent).toContain('Limita administrativă nu este disponibilă');
    });
    expect(content.querySelector('.map-message')).toBeNull();
    expect(content.querySelector('arcgis-map arcgis-zoom')).not.toBeNull();
  });

  it('presents a Romanian error and aborts initialization after an SDK failure', async () => {
    initialize.mockRejectedValue(new Error('WebGL unavailable'));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => {
      expect(content.querySelector('[role=status]')?.textContent).toContain('Harta nu s-a putut încărca');
    });
    expect(initialize.mock.calls[0][2].aborted).toBe(true);
    expect(content.querySelector('arcgis-map')).toBeNull();
  });

  it('signals the map runtime to release its resources on destruction', async () => {
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const signal: AbortSignal = initialize.mock.calls[0][2];
    const cleanup = vi.fn();
    signal.addEventListener('abort', cleanup, { once: true });

    fixture.destroy();
    expect(signal.aborted).toBe(true);
    expect(cleanup).toHaveBeenCalledOnce();
  });
});
