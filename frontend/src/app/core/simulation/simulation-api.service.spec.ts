import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import type { User } from 'firebase/auth';
import { FirebaseService, FirebaseSession } from '../firebase/firebase.service';
import { SimulationApi } from './simulation-api.service';

describe('SimulationApi', () => {
  const timestamp = '2026-01-02T00:00:00Z';
  const user = { uid: 'demo' } as User;
  const sessionState = signal<FirebaseSession>({ status: 'unauthenticated' });
  const fetch = vi.fn();
  const getIdToken = vi.fn();
  let api: SimulationApi;

  beforeEach(() => {
    sessionState.set({ status: 'authenticated', role: 'analyst', user });
    getIdToken.mockReset().mockResolvedValue('test-token');
    fetch.mockReset();
    vi.stubGlobal('fetch', fetch);
    TestBed.configureTestingModule({ providers: [{ provide: FirebaseService, useValue: { sessionState, getIdToken } }] });
    api = TestBed.inject(SimulationApi);
  });

  afterEach(() => vi.unstubAllGlobals());

  it('reads the typed run detail and route stop data from their authorized paths', async () => {
    const run = {
      run_id: 'run-1', scenario_id: 'scenario-1', gis_dataset_id: 'release-1', strategy: 'traditional', status: 'completed',
      threshold_basis_points: 8000, seed: '-9007199254740993', state_version: '123', horizon_ms: '9007199254740993',
      telemetry_interval_ms: 5000, sim_start_at: timestamp, simulated_at: timestamp, created_at: timestamp,
      initialized_at: null, ended_at: null,
    };
    const route = {
      run_id: 'run-1', route_id: 'route-1', vehicle_id: 'vehicle-1', fraction_code: 'RESIDUAL', replaces_route_id: null,
      geometry: { type: 'LineString', coordinates: [[26, 44], [26.1, 44.1]] }, planned_distance_m: 1500,
      status: 'planned', created_sim_at: timestamp, activated_sim_at: null, closed_sim_at: null,
      stops: [{ stop_no: 1, fraction_code: 'RESIDUAL', status: 'planned', request_id: 'request-1', disposal_point_id: null,
        planned_sim_at: null, container_id: 'container-1', run_platform_id: 'platform-1', longitude: 26.1, latitude: 44.1,
        routing_node: '9007199254740993' }],
    };
    fetch.mockResolvedValueOnce(Response.json({ data: run })).mockResolvedValueOnce(Response.json({ data: [route] }));
    const signal = new AbortController().signal;
    expect(await api.run('run-1', signal)).toEqual(run);
    expect(await api.routes('run-1', signal)).toEqual([route]);
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/v1/runs/run-1', '/api/v1/runs/run-1/routes']);
    expect(getIdToken).toHaveBeenCalledTimes(2);
  });

  it('rejects invalid envelopes, cross-run data, and non-terminal operation records', async () => {
    fetch.mockResolvedValueOnce(Response.json({ data: null }));
    fetch.mockResolvedValueOnce(Response.json({ data: [{ run_id: 'another-run' }] }));
    fetch.mockResolvedValueOnce(Response.json({ data: [{ run_id: 'run-1', status: 'executing' }] }));
    const signal = new AbortController().signal;
    for (let count = 0; count < 3; count++) {
      await expect(api.operations('run-1', signal)).rejects.toThrow('Invalid simulation response');
    }
  });

  it('does not request a token for unsafe paths or unauthorized roles', async () => {
    const signal = new AbortController().signal;
    await expect(api.operations('https://external.test', signal)).rejects.toThrow('Invalid run identifier');
    await expect(api.operations('..', signal)).rejects.toThrow('Invalid run identifier');
    sessionState.set({ status: 'authenticated', role: 'administrator', user });
    await expect(api.runs(signal)).rejects.toThrow('Simulation authorization required');
    expect(fetch).not.toHaveBeenCalled();
    expect(getIdToken).not.toHaveBeenCalled();
  });

  it('discards an old token if authorization changes before the request can send it', async () => {
    let resolve!: (token: string) => void;
    getIdToken.mockReturnValueOnce(new Promise<string>((done) => { resolve = done; }));
    const pending = api.runs(new AbortController().signal);
    sessionState.set({ status: 'role-missing', user });
    resolve('obsolete-token');
    await expect(pending).rejects.toThrow('Simulation authorization changed');
    expect(fetch).not.toHaveBeenCalled();
  });
});
