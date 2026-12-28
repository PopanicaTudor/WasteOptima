import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import type { User } from 'firebase/auth';
import { FirebaseService } from '../../../core/firebase/firebase.service';
import { DashboardRunState } from '../../../core/simulation/dashboard-run.state';
import { RealtimeSimulation } from '../../../core/simulation/realtime-simulation.service';
import { centerFromBoundary, loadMapCenter, SECTOR_6_FALLBACK } from './gis-map.config';
import { GisMap, GIS_MAP_LOADER } from './gis-map';

@Component({ imports: [GisMap], providers: [DashboardRunState], template: '<app-gis-map [operational]="true" />' })
class OperationalMapFixture {}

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
  const layers = {
    addBoundary: vi.fn(), addPlatforms: vi.fn(), showRun: vi.fn(), showRoutes: vi.fn(),
    setFraction: vi.fn(), setVehiclesVisible: vi.fn(), setRouteFilter: vi.fn(),
  };
  const fetchReference = vi.fn();
  const fetchSimulation = vi.fn();
  const fetchVehicles = vi.fn();
  const getIdToken = vi.fn();
  beforeEach(() => {
    layers.addBoundary.mockReset().mockResolvedValue(undefined);
    layers.addPlatforms.mockReset().mockResolvedValue(undefined);
    layers.showRun.mockReset().mockResolvedValue(undefined);
    layers.showRoutes.mockReset().mockResolvedValue(undefined);
    layers.setFraction.mockReset();
    layers.setVehiclesVisible.mockReset();
    fetchSimulation.mockReset().mockImplementation(() => Promise.resolve(Response.json({ data: [] })));
    fetchVehicles.mockReset().mockImplementation(() => Promise.resolve(Response.json({ data: [] })));
    getIdToken.mockReset().mockResolvedValue('test-token');
    fetchReference.mockReset().mockResolvedValue(Response.json({ data: [] }));
    initialize.mockReset().mockResolvedValue(layers);
    vi.stubGlobal('fetch', (url: string | URL, options: RequestInit) => {
      if (url === '/api/v1/gis/platforms') return fetchReference(url, options);
      if (typeof url === 'string' && url.endsWith('/vehicles')) return fetchVehicles(url, options);
      if (typeof url === 'string' && url.endsWith('/routes')) return Promise.resolve(Response.json({ data: [] }));
      if (typeof url === 'string' && url.startsWith('/api/v1/runs')) return fetchSimulation(url, options);
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    TestBed.configureTestingModule({
      imports: [GisMap, OperationalMapFixture],
      providers: [
        { provide: RealtimeSimulation, useValue: { connection: signal('disconnected'), observe: vi.fn() } },
        { provide: GIS_MAP_LOADER, useValue: initialize },
        { provide: FirebaseService, useValue: {
          getIdToken, sessionState: signal({ status: 'authenticated', role: 'operator', user: { uid: 'demo' } as User }),
        } },
      ],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  function runDetail(run: { run_id: string; created_at: string }) {
    return { ...run, scenario_id: 'scenario', gis_dataset_id: 'release', seed: '1', state_version: '1',
      horizon_ms: '10000', telemetry_interval_ms: 5000, sim_start_at: run.created_at, simulated_at: run.created_at,
      initialized_at: null, ended_at: null };
  }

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
    expect(content.querySelector('.map-controls')).toBeNull();
    expect(fetchSimulation).not.toHaveBeenCalled();
    expect(fetchVehicles).not.toHaveBeenCalled();
    expect(getIdToken).not.toHaveBeenCalled();
    expect(fetchReference).toHaveBeenCalledWith('/api/v1/gis/platforms', { signal: expect.anything() });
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

  it('selects the latest run and ignores a late response from a previous selection', async () => {
    const latest = {
      run_id: 'latest', strategy: 'traditional', status: 'completed',
      created_at: '2026-01-02T00:00:00Z', threshold_basis_points: 8000,
    };
    const older = { ...latest, run_id: 'older', created_at: '2026-01-01T00:00:00Z', threshold_basis_points: 3000 };
    const container = {
      run_id: 'older', container_id: 'older-container', run_platform_id: 'older-platform', platform_label: 'Platformă test',
      longitude: 26.02, latitude: 44.44, fraction_code: 'RESIDUAL', volume_ml: '30', capacity_ml: '100',
      reference_platform_id: null, routing_node: '1', initial_volume_ml: '0', excess_generated_ml: '0',
      status: 'available', last_simulated_at: null,
    };
    const vehicle = {
      run_id: 'older', vehicle_id: '00000000-0000-4000-8000-000000000001', logical_key: 'vehicle-1',
      longitude: 26.02, latitude: 44.44, fraction_code: 'RESIDUAL', capacity_ml: '100', load_ml: '0',
      distance_travelled_mm: '0', status: 'idle', last_simulated_at: null,
    };
    let respond!: (response: Response) => void;
    let respondWithVehicles!: (response: Response) => void;
    let latestSignal: AbortSignal | undefined;
    let latestVehicleSignal: AbortSignal | undefined;
    fetchSimulation.mockImplementation((url: string, { signal }: { signal: AbortSignal }) => {
      if (url === '/api/v1/runs') return Promise.resolve(Response.json({ data: [latest, older] }));
      if (url.endsWith('/latest')) return Promise.resolve(Response.json({ data: runDetail(latest) }));
      if (url.endsWith('/older')) return Promise.resolve(Response.json({ data: runDetail(older) }));
      if (url.includes('/latest/')) {
        latestSignal = signal;
        return new Promise<Response>((resolve) => { respond = resolve; });
      }
      return Promise.resolve(Response.json({ data: [container] }));
    });
    fetchVehicles.mockImplementation((url: string, { signal }: { signal: AbortSignal }) => {
      if (url.includes('/latest/')) {
        latestVehicleSignal = signal;
        return new Promise<Response>((resolve) => { respondWithVehicles = resolve; });
      }
      return Promise.resolve(Response.json({ data: [vehicle] }));
    });

    const fixture = TestBed.createComponent(OperationalMapFixture);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    const status = () => content.querySelector('.operational-status')?.textContent;
    const run = content.querySelector<HTMLSelectElement>('.map-controls select')!;
    await vi.waitFor(() => {
      expect(run.value).toBe('latest');
      expect(status()).toContain('Se încarcă datele containerelor');
      expect(content.querySelector('.vehicle-status')?.textContent).toContain('Se încarcă vehiculele');
    });
    run.value = 'older';
    run.dispatchEvent(new Event('change'));
    await vi.waitFor(() => {
      expect(status()).toContain('Platforme active: 1');
      expect(status()).toContain('Containere în filtru: 1');
      expect(content.querySelector('.map-legend')?.textContent).toContain('Prag atins, de la 30%');
      expect(content.querySelector('.vehicle-status')?.textContent).toContain('Vehicule în filtru: 1 din 1');
    });
    expect(latestSignal?.aborted).toBe(true);
    expect(latestVehicleSignal?.aborted).toBe(true);

    respond(Response.json({ data: [{ ...container, run_id: 'latest', run_platform_id: 'stale-platform' }] }));
    respondWithVehicles(Response.json({ data: [{ ...vehicle, run_id: 'latest', logical_key: 'stale-vehicle' }] }));
    await fixture.whenStable();
    expect(layers.showRun.mock.lastCall?.[1]).toMatchObject({
      threshold: 3000, platforms: [{ id: 'older-platform' }],
    });
    expect(layers.showRun.mock.lastCall?.[2]).toEqual([vehicle]);

    const fraction = content.querySelectorAll<HTMLSelectElement>('.map-controls select')[1];
    fraction.value = 'PAPER_CARDBOARD';
    fraction.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(status()).toContain('Containere în filtru: 0'));
    expect(layers.setFraction).toHaveBeenLastCalledWith('PAPER_CARDBOARD');
    expect(content.querySelector('.vehicle-status')?.textContent).toContain('Vehicule în filtru: 0 din 1');

    const toggle = content.querySelector<HTMLInputElement>('.vehicle-toggle input')!;
    expect(toggle.checked).toBe(true);
    toggle.click();
    await vi.waitFor(() => expect(layers.setVehiclesVisible).toHaveBeenLastCalledWith(false));
    expect(content.querySelector('.vehicle-status')?.textContent).toContain('Marcaje ascunse');

    content.querySelector<HTMLButtonElement>('.map-controls button')!.click();
    await vi.waitFor(() => expect(fetchSimulation).toHaveBeenCalledTimes(10));
    expect(fetchVehicles).toHaveBeenCalledTimes(3);
    expect(run.value).toBe('older');
    for (const [, options] of [...fetchSimulation.mock.calls, ...fetchVehicles.mock.calls]) {
      expect(options).toMatchObject({ headers: { Authorization: 'Bearer test-token' }, redirect: 'error' });
    }
  });

  it('shows vehicle API failures and empty results independently of loaded containers', async () => {
    const run = {
      run_id: 'active', strategy: 'traditional', status: 'completed',
      created_at: '2026-01-02T00:00:00Z', threshold_basis_points: 8000,
    };
    const container = {
      run_id: 'active', container_id: 'active-container', run_platform_id: 'active-platform', platform_label: 'Platformă test',
      longitude: 26.02, latitude: 44.44, fraction_code: 'RESIDUAL', volume_ml: '30', capacity_ml: '100',
      reference_platform_id: null, routing_node: '1', initial_volume_ml: '0', excess_generated_ml: '0',
      status: 'available', last_simulated_at: null,
    };
    fetchSimulation.mockImplementation((url: string) =>
      Promise.resolve(Response.json({ data: url === '/api/v1/runs' ? [run]
        : url.endsWith('/active') ? runDetail(run) : [container] })),
    );
    fetchVehicles.mockResolvedValueOnce(new Response(null, { status: 503 }));
    const fixture = TestBed.createComponent(OperationalMapFixture);
    const content: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => {
      expect(content.querySelector('.vehicle-status')?.textContent).toContain('Datele vehiculelor nu s-au putut încărca');
      expect(content.querySelector('.operational-status')?.textContent).toContain('Containere în filtru: 1');
    });
    content.querySelector<HTMLButtonElement>('.map-controls button')!.click();
    await vi.waitFor(() => expect(content.querySelector('.vehicle-status')?.textContent)
      .toContain('Simularea nu are vehicule'));
    expect(content.querySelector('arcgis-map arcgis-zoom')).not.toBeNull();
  });

  it('shows an operational API error and recovers to an empty state after refresh', async () => {
    fetchSimulation.mockResolvedValueOnce(new Response(null, { status: 503 }));
    const fixture = TestBed.createComponent(OperationalMapFixture);
    const content: HTMLElement = fixture.nativeElement;
    const status = () => content.querySelector('.operational-status')?.textContent;
    await vi.waitFor(() => expect(status()).toContain('Lista simulărilor nu s-a putut încărca'));
    expect(content.querySelector('arcgis-map arcgis-zoom')).not.toBeNull();
    content.querySelector<HTMLButtonElement>('.map-controls button')!.click();
    await vi.waitFor(() => expect(status()).toContain('Nu există simulări disponibile'));
  });
});
