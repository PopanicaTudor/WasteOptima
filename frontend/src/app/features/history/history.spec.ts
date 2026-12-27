import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import type { User } from 'firebase/auth';
import { FirebaseService, FirebaseSession } from '../../core/firebase/firebase.service';
import { CollectionOperation } from '../../core/simulation/simulation.models';
import { History } from './history';

const latest = {
  run_id: 'latest', strategy: 'traditional', status: 'completed',
  created_at: '2026-01-02T00:00:00Z', threshold_basis_points: 8000,
};
const older = { ...latest, run_id: 'older', created_at: '2026-01-01T00:00:00Z' };
const success: CollectionOperation = {
  run_id: 'latest', operation_id: 'operation-1', route_id: 'route-1', stop_no: 1, attempt_no: 2,
  fraction_code: 'PLASTIC_METAL', vehicle_id: 'vehicle-1', vehicle_logical_key: 'Vehicul 1',
  request_id: 'request-1', container_id: 'container-1', run_platform_id: 'platform-1', reference_platform_id: 17,
  platform_label: 'Platformă test', platform_logical_key: 'platform-1', disposal_point_id: null, disposal_point_name: null,
  longitude: 26.02, latitude: 44.44, status: 'succeeded', actual_volume_ml: '9007199254740993001',
  started_sim_at: '2026-01-02T12:00:00Z', finished_sim_at: '2026-01-02T12:03:00Z', failure_code: null,
};
const failure: CollectionOperation = {
  ...success, operation_id: 'operation-2', fraction_code: 'RESIDUAL', status: 'failed', actual_volume_ml: null,
  started_sim_at: null, finished_sim_at: '2026-01-02T12:02:00Z', failure_code: 'blocked',
};

describe('History', () => {
  const user = { uid: 'uid' } as User;
  const sessionState = signal<FirebaseSession>({ status: 'unauthenticated' });
  const runs = vi.fn();
  const operations = vi.fn();
  const getIdToken = vi.fn();

  beforeEach(() => {
    sessionState.set({ status: 'authenticated', role: 'operator', user });
    getIdToken.mockReset().mockResolvedValue('test-token');
    runs.mockReset().mockImplementation(() => Promise.resolve(Response.json({ data: [latest, older] })));
    operations.mockReset().mockImplementation(() => Promise.resolve(Response.json({ data: [success, failure] })));
    vi.stubGlobal('fetch', (url: string, options: RequestInit) =>
      (url === '/api/v1/runs' ? runs : operations)(url, options));
    TestBed.configureTestingModule({
      imports: [History], providers: [{ provide: FirebaseService, useValue: { sessionState, getIdToken } }],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  function choose(select: HTMLSelectElement, value: string): void {
    select.value = value;
    select.dispatchEvent(new Event('change'));
  }

  it('shows the latest history, exact liters, UTC timestamps and independent filters', async () => {
    const fixture = TestBed.createComponent(History);
    const page: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => expect(page.querySelectorAll('tbody tr')).toHaveLength(2));
    const [run, fraction, status] = page.querySelectorAll('select');
    expect(run.value).toBe('latest');
    expect(page.textContent).toContain('Platformă test');
    expect(page.textContent).toContain('Vehicul 1');
    expect(page.textContent).toContain('Reușită');
    expect(page.textContent).toContain('Eșuată');
    expect(page.textContent).toContain('blocked');
    expect(page.textContent).toContain('Indisponibil');
    expect(page.textContent?.replace(/[.\s]/g, '')).toContain('9007199254740993,001L');
    expect(page.querySelector('time')?.getAttribute('datetime')).toBe(success.started_sim_at);
    expect(page.querySelector('time')?.textContent).toContain('UTC');
    expect(operations).toHaveBeenCalledWith('/api/v1/runs/latest/operations', expect.objectContaining({
      headers: { Authorization: 'Bearer test-token' }, mode: 'same-origin', redirect: 'error',
    }));

    choose(fraction, 'RESIDUAL');
    await vi.waitFor(() => expect(page.querySelectorAll('tbody tr')).toHaveLength(1));
    expect(page.querySelector('tbody')?.textContent).toContain('blocked');
    choose(status, 'succeeded');
    await vi.waitFor(() => expect(page.textContent).toContain('Nicio operațiune pentru filtrele selectate'));
    expect(operations).toHaveBeenCalledOnce();
  });

  it('reports a malformed response and shows legitimate empty history after manual refresh', async () => {
    operations.mockResolvedValueOnce(Response.json({ data: [{ ...success, actual_volume_ml: 123 }] }));
    operations.mockResolvedValueOnce(Response.json({ data: [] }));
    const fixture = TestBed.createComponent(History);
    const page: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => expect(page.querySelector('[role=alert]')?.textContent).toContain('Istoricul nu s-a putut încărca'));
    page.querySelector<HTMLButtonElement>('button')!.click();
    await vi.waitFor(() => expect(page.textContent).toContain('Simularea nu are operațiuni finalizate'));
    expect(page.querySelector('table')).toBeNull();
    expect(runs).toHaveBeenCalledTimes(2);
  });

  it('aborts obsolete requests when switching runs and ignores a late response', async () => {
    let respond!: (data: Response) => void;
    operations.mockReturnValueOnce(new Promise<Response>((resolve) => { respond = resolve; }));
    operations.mockResolvedValueOnce(Response.json({ data: [{ ...success, run_id: 'older', platform_label: 'Altă locație' }] }));
    const fixture = TestBed.createComponent(History);
    const page: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => expect(operations).toHaveBeenCalledOnce());
    const first = operations.mock.calls[0][1].signal as AbortSignal;
    expect(page.textContent).toContain('Se încarcă istoricul');
    choose(page.querySelector('select')!, 'older');
    await vi.waitFor(() => expect(page.textContent).toContain('Altă locație'));
    expect(first.aborted).toBe(true);
    respond(Response.json({ data: [success] }));
    await fixture.whenStable();
    expect(page.querySelector('tbody')?.textContent).toContain('Altă locație');
    expect(page.textContent).not.toContain('Platformă test');
  });

  it('cancels work on role changes, logout and navigation away', async () => {
    operations.mockImplementation(() => new Promise<Response>(() => {}));
    const fixture = TestBed.createComponent(History);
    const page: HTMLElement = fixture.nativeElement;
    const request = (index: number) => operations.mock.calls[index][1].signal as AbortSignal;
    await vi.waitFor(() => expect(operations).toHaveBeenCalledTimes(1));

    sessionState.set({ status: 'authenticated', role: 'analyst', user });
    await vi.waitFor(() => expect(operations).toHaveBeenCalledTimes(2));
    expect(request(0).aborted).toBe(true);

    sessionState.set({ status: 'unauthenticated' });
    await vi.waitFor(() => expect(request(1).aborted).toBe(true));
    expect(page.querySelector('select')).toBeNull();

    sessionState.set({ status: 'authenticated', role: 'operator', user });
    await vi.waitFor(() => expect(operations).toHaveBeenCalledTimes(3));
    fixture.destroy();
    expect(request(2).aborted).toBe(true);
  });
});
