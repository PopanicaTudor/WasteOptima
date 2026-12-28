import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import type { User } from 'firebase/auth';
import type { FirebaseConnectionState } from '../../core/firebase/firebase.service';
import { DashboardRunState } from '../../core/simulation/dashboard-run.state';
import { largeVersion, otherRunId, runId, vehicleId, wireProjection } from '../../core/simulation/realtime-fixture.spec-data';
import { parseProjection } from '../../core/simulation/realtime-projection';
import { ProjectionEvent, RealtimeSimulation } from '../../core/simulation/realtime-simulation.service';
import { SimulationApi } from '../../core/simulation/simulation-api.service';
import { sampleRoute } from '../../shared/components/gis-map/gis-map.routes.spec-data';
import type { RunRoute } from '../../core/simulation/simulation.models';
import { GIS_MAP_LOADER } from '../../shared/components/gis-map/gis-map';
import { Dashboard } from './dashboard';

describe('Live dashboard', () => {
  type Authorization = ReturnType<SimulationApi['authorization']>;
  const project = (version = largeVersion, fill = 10_000, id = runId) => parseProjection(wireProjection(version, fill, id), id)!;
  const authorization = signal<Authorization>(null);
  const connection = signal<FirebaseConnectionState>('connected');
  const api = { authorization, runs: vi.fn(), run: vi.fn(), containers: vi.fn(), vehicles: vi.fn(), routes: vi.fn() };
  const listeners: { id: string; abort: AbortSignal; receive: (event: ProjectionEvent) => void }[] = [];
  const layer = { addBoundary: vi.fn(), addPlatforms: vi.fn(), showRun: vi.fn(), showRoutes: vi.fn(),
    setFraction: vi.fn(), setVehiclesVisible: vi.fn(), setRouteFilter: vi.fn() };
  const initialize = vi.fn();
  const tokenSession = (role: 'operator' | 'analyst' = 'operator', uid = 'operator'): Authorization =>
    ({ role, status: 'authenticated', user: { uid } as User });

  beforeEach(() => {
    listeners.length = 0;
    authorization.set(tokenSession());
    connection.set('connected');
    api.runs.mockReset().mockResolvedValue([project().run, project('4', 1000, otherRunId).run]);
    api.run.mockReset().mockImplementation((id) => Promise.resolve(project('1', 1000, id).run));
    api.containers.mockReset().mockImplementation((id) => Promise.resolve(project('1', 1000, id).containers));
    api.vehicles.mockReset().mockImplementation((id) => Promise.resolve(project('1', 1000, id).vehicles));
    api.routes.mockReset().mockResolvedValue([]);
    layer.showRun.mockReset().mockResolvedValue(undefined);
    layer.showRoutes.mockReset().mockResolvedValue(undefined);
    layer.setRouteFilter.mockClear();
    layer.addPlatforms.mockReset().mockResolvedValue(undefined);
    layer.addBoundary.mockReset().mockResolvedValue(undefined);
    layer.setFraction.mockClear();
    layer.setVehiclesVisible.mockClear();
    initialize.mockReset().mockResolvedValue(layer);
    vi.stubGlobal('fetch', vi.fn().mockImplementation((url) => Promise.resolve(url === '/api/v1/gis/platforms'
      ? Response.json({ data: [] }) : new Response(null, { status: 404 }))));
    TestBed.configureTestingModule({ imports: [Dashboard], providers: [
      { provide: SimulationApi, useValue: api }, { provide: GIS_MAP_LOADER, useValue: initialize },
      { provide: RealtimeSimulation, useValue: { connection, observe: (id: string, abort: AbortSignal,
        receive: (event: ProjectionEvent) => void) => listeners.push({ id, abort, receive }) } },
    ] });
  });

  afterEach(() => vi.unstubAllGlobals());

  function show(version = largeVersion, fill = 10_000, index = 0) {
    const listener = listeners[index];
    listener.receive({ kind: 'value', projection: project(version, fill, listener.id) });
  }

  it('updates cards, alerts and both map layers automatically and preserves map and controls', async () => {
    const fixture = TestBed.createComponent(Dashboard);
    const page: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => expect(page.textContent).toContain('Date REST'));
    listeners[0].receive({ kind: 'missing' });
    show();
    await vi.waitFor(() => expect(page.querySelector('.run-state')?.textContent).toContain('Date în timp real'));
    const map = page.querySelector('arcgis-map');
    const values = () => [...page.querySelectorAll('app-metric-card p')].map((p) => p.textContent?.trim().charAt(0));
    expect(values()).toEqual(['1', '1', '1', '1', '—']);
    expect(page.querySelector('.alerts')?.textContent).toContain('Umplere 100%');
    expect(page.querySelector('.alerts')?.textContent).toContain('Platformă de test');
    expect(page.querySelector('.run-state')?.textContent).toContain('UTC');
    const selects = page.querySelectorAll('select');
    selects[1].value = 'RESIDUAL';
    selects[1].dispatchEvent(new Event('change'));
    const toggle = page.querySelector<HTMLInputElement>('input[type=checkbox]')!;
    toggle.click();
    const changed = wireProjection('9007199254740994', 4000);
    changed.vehicles[vehicleId].longitude = 26.03;
    listeners[0].receive({ kind: 'value', projection: parseProjection(changed, runId)! });
    await vi.waitFor(() => expect(page.textContent).toContain('Nu există alerte active'));
    expect(values()).toEqual(['1', '1', '0', '0', '—']);
    expect(page.querySelector('.alerts')).toBeNull();
    expect(layer.showRun.mock.lastCall?.[1].platforms[0].containers[0].fillBasisPoints).toBe(4000);
    expect(layer.showRun.mock.lastCall?.[2][0].longitude).toBe(26.03);
    expect(page.querySelector('arcgis-map')).toBe(map);
    expect(initialize).toHaveBeenCalledOnce();
    expect(layer.addBoundary).toHaveBeenCalledOnce();
    expect(selects[1].value).toBe('RESIDUAL');
    expect(toggle.checked).toBe(false);
    page.querySelector<HTMLButtonElement>('.map-controls button')!.click();
    await vi.waitFor(() => expect(api.runs).toHaveBeenCalledTimes(2));
    expect(listeners).toHaveLength(1);
  });

  it('keeps the newest BigInt version and marks invalid or disconnected data stale', async () => {
    const fixture = TestBed.createComponent(Dashboard);
    await vi.waitFor(() => expect(listeners).toHaveLength(1));
    const state = fixture.debugElement.injector.get(DashboardRunState);
    show();
    const first = state.data();
    show(largeVersion);
    show('9007199254740992', 4000);
    expect(state.data()).toBe(first);
    show(largeVersion, 4000);
    expect(state.state()).toBe('stale');
    expect(state.data()).toBe(first);
    show(largeVersion);
    expect(state.state()).toBe('live');
    connection.set('disconnected');
    expect(state.state()).toBe('stale');
    expect(state.data()).toBe(first);
    connection.set('connected');
    expect(state.state()).toBe('live');
    listeners[0].receive({ kind: 'invalid' });
    expect(state.state()).toBe('stale');
    listeners[0].receive({ kind: 'missing' });
    expect(state.data()).toBe(first);
    show('9007199254740994', 4000);
    expect(state.state()).toBe('live');
    expect(state.data()?.run.state_version).toBe('9007199254740994');
  });

  it('aborts late REST, old subscriptions, and protected work on authorization loss and destruction', async () => {
    let respond!: (rows: unknown[]) => void;
    api.containers.mockReturnValueOnce(new Promise((resolve) => { respond = resolve; }));
    const fixture = TestBed.createComponent(Dashboard);
    const state = fixture.debugElement.injector.get(DashboardRunState);
    await vi.waitFor(() => expect(api.containers).toHaveBeenCalledOnce());
    show();
    expect(api.containers.mock.calls[0][1].aborted).toBe(true);
    respond([]);
    await fixture.whenStable();
    expect(state.data()?.source).toBe('live');
    state.selectRun(otherRunId);
    expect(listeners[0].abort.aborted).toBe(true);
    expect(state.data()).toBeNull();
    show('9007199254740994', 1000);
    expect(state.data()).toBeNull();
    show('9007199254740994', 1000, 1);
    expect(state.data()?.run.run_id).toBe(otherRunId);

    authorization.set(tokenSession('analyst'));
    expect(state.data()).toBeNull();
    await vi.waitFor(() => expect(listeners[1].abort.aborted).toBe(true));
    authorization.set(tokenSession('operator', 'new-user'));
    await vi.waitFor(() => expect(listeners).toHaveLength(3));
    expect(state.data()?.run.state_version).not.toBe('9007199254740994');
    authorization.set(null);
    await vi.waitFor(() => expect(listeners[2].abort.aborted).toBe(true));
    authorization.set(tokenSession());
    await vi.waitFor(() => expect(listeners).toHaveLength(4));
    fixture.destroy();
    expect(listeners[3].abort.aborted).toBe(true);
  });

  it('checks both REST reads share a run version and keeps a newer REST fallback than RTDB', async () => {
    api.run.mockResolvedValueOnce(project('3').run).mockResolvedValueOnce(project('4').run)
      .mockResolvedValue(project('4').run);
    const fixture = TestBed.createComponent(Dashboard);
    const state = fixture.debugElement.injector.get(DashboardRunState);
    await vi.waitFor(() => expect(state.state()).toBe('rest'));
    expect(api.containers).toHaveBeenCalledTimes(2);
    expect(api.run).toHaveBeenCalledTimes(4);
    show('3', 4000);
    expect(state.state()).toBe('rest');
    state.selectRun(otherRunId);
    state.selectRun(runId);
    show('3', 4000, 2);
    expect(state.data()?.run.state_version).toBe('4');
    show('4', 4000, 2);
    expect(state.state()).toBe('live');
  });

  it('uses REST route data independently of live telemetry and applies fraction, route and visibility controls', async () => {
    const first = sampleRoute(runId);
    const other = { ...sampleRoute(runId, 'route-2'), fraction_code: 'BIODEGRADABLE', stops: [] } as const;
    api.routes.mockResolvedValue([first, other]);
    const fixture = TestBed.createComponent(Dashboard);
    const page: HTMLElement = fixture.nativeElement;
    const status = () => page.querySelector('.route-status')?.textContent;
    await vi.waitFor(() => expect(status()).toContain('Trasee în filtru: 2 din 2'));
    expect(status()).toContain('Opriri pe hartă: 2 din 3');
    expect(status()).toContain('Date REST');
    expect(page.querySelector('.route-legend')?.textContent).toContain('Înlocuit');
    const count = layer.showRoutes.mock.calls.length;
    show();
    show('9007199254740994', 1000);
    await fixture.whenStable();
    expect(api.routes).toHaveBeenCalledOnce();
    expect(layer.showRoutes).toHaveBeenCalledTimes(count);

    const routeSelect = page.querySelector<HTMLSelectElement>('.route-select')!;
    routeSelect.value = first.route_id;
    routeSelect.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(status()).toContain('Trasee în filtru: 1 din 2'));
    expect(layer.setRouteFilter.mock.lastCall?.[0]).toMatchObject({ routeId: first.route_id, visible: true });
    const fraction = page.querySelectorAll<HTMLSelectElement>('.map-controls select')[1];
    fraction.value = 'PAPER_CARDBOARD';
    fraction.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(status()).toContain('Niciun traseu pentru filtrele selectate'));
    expect(layer.setRouteFilter.mock.lastCall?.[0]).toMatchObject({ routeId: '', fraction: 'PAPER_CARDBOARD' });
    const toggle = [...page.querySelectorAll('label')].find((label) => label.textContent?.includes('Afișează traseele'))!;
    toggle.querySelector('input')!.click();
    await vi.waitFor(() => expect(layer.setRouteFilter.mock.lastCall?.[0]).toMatchObject({ visible: false }));
    expect(api.routes).toHaveBeenCalledOnce();
    expect(layer.showRoutes).toHaveBeenCalledTimes(count);
  });

  it('cancels route requests across selections, refreshes the selected route list, and clears it on logout', async () => {
    let reply!: (routes: RunRoute[]) => void;
    api.routes.mockReturnValueOnce(new Promise<RunRoute[]>((resolve) => { reply = resolve; }))
      .mockResolvedValueOnce([]).mockRejectedValueOnce(new Error('REST unavailable'))
      .mockResolvedValueOnce([sampleRoute(otherRunId)]);
    const fixture = TestBed.createComponent(Dashboard);
    const page: HTMLElement = fixture.nativeElement;
    const state = fixture.debugElement.injector.get(DashboardRunState);
    const status = () => page.querySelector('.route-status')?.textContent;
    await vi.waitFor(() => expect(status()).toContain('Se încarcă traseele din REST'));
    state.selectRun(otherRunId);
    await vi.waitFor(() => expect(status()).toContain('Simularea nu are trasee salvate'));
    expect(api.routes.mock.calls[0][1].aborted).toBe(true);
    reply([sampleRoute(runId)]);
    await fixture.whenStable();
    expect(state.routes()).toEqual([]);

    const refresh = page.querySelector<HTMLButtonElement>('.map-controls button')!;
    refresh.click();
    await vi.waitFor(() => expect(status()).toContain('Traseele nu s-au putut încărca din REST'));
    expect(page.querySelector('arcgis-map')).not.toBeNull();
    refresh.click();
    await vi.waitFor(() => expect(state.routes()).toEqual([sampleRoute(otherRunId)]));
    expect(api.routes.mock.calls.map(([id]) => id)).toEqual([runId, otherRunId, otherRunId, otherRunId]);

    let afterLogout!: (routes: RunRoute[]) => void;
    api.routes.mockReturnValueOnce(new Promise<RunRoute[]>((resolve) => { afterLogout = resolve; }));
    await state.refresh();
    authorization.set(null);
    afterLogout([sampleRoute(otherRunId)]);
    await vi.waitFor(() => expect(api.routes.mock.calls[4][1].aborted).toBe(true));
    expect(state.routes()).toEqual([]);
    expect(layer.showRoutes.mock.lastCall?.[0]).toEqual([]);
  });
});
