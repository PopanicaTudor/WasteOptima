import { computed, DestroyRef, effect, inject, Injectable, signal, untracked } from '@angular/core';
import { projectionSignature, RealtimeProjection } from './realtime-projection';
import { ProjectionEvent, RealtimeSimulation } from './realtime-simulation.service';
import { SimulationApi } from './simulation-api.service';
import { RunContainerRow, RunRoute, RunVehicle, SimulationRun, SimulationRunDetail } from './simulation.models';

type RestData = { run: SimulationRunDetail; containers: RunContainerRow[] | null; vehicles: RunVehicle[] | null };
type DisplayData = (RestData & { source: 'rest' }) | (RealtimeProjection & { source: 'live' });
type LoadingState = 'loading' | 'ready' | 'error';
type Authorization = NonNullable<ReturnType<SimulationApi['authorization']>>;

@Injectable()
export class DashboardRunState {
  private readonly api = inject(SimulationApi);
  private readonly realtime = inject(RealtimeSimulation);
  private readonly authorization = computed(() => {
    const current = this.api.authorization();
    return current?.role === 'operator' ? current : null;
  });
  private session: Authorization | null = null;
  private selected?: AbortController;
  private listRequest?: AbortController;
  private restRequest?: AbortController;
  private routeRequest?: AbortController;
  private listener?: AbortController;
  private readonly retained = new Map<string, { data: DisplayData; signature?: string }>();
  private readonly bundle = signal<DisplayData | null>(null);
  private readonly liveState = signal<'waiting' | 'valid' | 'problem'>('waiting');
  private listenerClosed = false;
  private readonly runsValue = signal<SimulationRun[]>([]);
  private readonly selectedId = signal('');
  private readonly listState = signal<LoadingState>('loading');
  private readonly fallbackState = signal<LoadingState>('loading');
  private readonly routeData = signal<RunRoute[]>([]);
  private readonly routeStatus = signal<LoadingState>('ready');

  readonly connection = this.realtime.connection;
  readonly runs = computed(() => {
    const runs = this.runsValue();
    return this.authorization() === this.session ? runs : [];
  });
  readonly selectedRunId = computed(() => {
    const id = this.selectedId();
    return this.authorization() === this.session ? id : '';
  });
  readonly runsState = this.listState.asReadonly();
  readonly routes = computed(() => {
    const routes = this.routeData();
    return this.authorization() === this.session ? routes : [];
  });
  readonly routesState = this.routeStatus.asReadonly();
  readonly data = computed(() => {
    const data = this.bundle();
    return this.authorization() === this.session ? data : null;
  });
  readonly run = computed(() => this.data()?.run ?? this.runs().find((run) => run.run_id === this.selectedRunId()));
  readonly state = computed(() => {
    const data = this.data();
    if (data?.source === 'live') {
      return this.liveState() === 'valid' && this.connection() === 'connected' ? 'live' : 'stale';
    }
    if (data) return this.fallbackState() === 'ready' ? 'rest' : 'stale';
    if (!this.selectedRunId() && this.runsState() === 'ready') return 'unselected';
    return this.fallbackState() === 'error' || this.runsState() === 'error' ? 'error' : 'loading';
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => this.cancelSession());
    effect(() => {
      const session = this.authorization();
      this.cancelSession();
      this.session = session;
      this.retained.clear();
      this.bundle.set(null);
      this.runsValue.set([]);
      this.selectedId.set('');
      this.routeData.set([]);
      this.routeStatus.set('ready');
      this.listState.set(session ? 'loading' : 'ready');
      if (session) untracked(() => void this.refresh());
    });
  }

  async refresh(): Promise<void> {
    const session = this.session;
    if (!session || this.authorization() !== session) return;
    this.listRequest?.abort();
    const request = this.listRequest = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(10_000)]);
    this.listState.set('loading');
    if (this.selected) this.loadRoutes(this.selectedId(), this.selected.signal);
    try {
      const runs = await this.api.runs(signal);
      signal.throwIfAborted();
      if (this.authorization() !== session) return;
      this.runsValue.set(runs);
      this.listState.set('ready');
      const selected = runs.find((run) => run.run_id === this.selectedId()) ?? runs[0];
      if (!selected || selected.run_id !== this.selectedId()) {
        this.openRun(selected?.run_id ?? '');
      } else if (this.selected) {
        if (this.listenerClosed) this.listen(selected.run_id, this.selected.signal);
        this.loadFallback(selected.run_id, this.selected.signal, true);
      }
    } catch {
      if (!request.signal.aborted && this.authorization() === session) this.listState.set('error');
    }
  }

  selectRun(runId: string): void {
    if (this.session && this.authorization() === this.session && runId !== this.selectedId()
        && this.runsValue().some((run) => run.run_id === runId)) this.openRun(runId);
  }

  private openRun(runId: string): void {
    this.cancelSelection();
    this.selectedId.set(runId);
    this.routeData.set([]);
    this.routeStatus.set(runId ? 'loading' : 'ready');
    this.liveState.set('waiting');
    this.fallbackState.set('loading');
    this.bundle.set(this.retained.get(runId)?.data ?? null);
    if (!runId) return;
    const controller = this.selected = new AbortController();
    this.listen(runId, controller.signal);
    this.loadFallback(runId, controller.signal);
    this.loadRoutes(runId, controller.signal);
  }

  private loadRoutes(runId: string, selection: AbortSignal): void {
    this.routeRequest?.abort();
    const request = this.routeRequest = new AbortController();
    const signal = AbortSignal.any([selection, request.signal, AbortSignal.timeout(10_000)]);
    this.routeData.set([]);
    this.routeStatus.set('loading');
    void this.api.routes(runId, signal).then((routes) => {
      signal.throwIfAborted();
      if (!this.current(selection)) return;
      this.routeData.set(routes);
      this.routeStatus.set('ready');
    }).catch(() => {
      if (this.current(selection) && !request.signal.aborted) this.routeStatus.set('error');
    });
  }

  private listen(runId: string, selection: AbortSignal): void {
    this.listener?.abort();
    this.listenerClosed = false;
    this.listener = new AbortController();
    const listener = AbortSignal.any([this.listener.signal, selection]);
    this.realtime.observe(runId, listener, (event) => {
      if (this.current(selection) && !listener.aborted) this.receive(runId, selection, event);
    });
  }

  private receive(runId: string, selection: AbortSignal, event: ProjectionEvent): void {
    if (event.kind !== 'value') {
      this.liveState.set('problem');
      this.listenerClosed = event.kind === 'unavailable' || event.kind === 'denied';
      if (event.kind === 'denied') {
        this.retained.delete(runId);
        this.restRequest?.abort();
        this.bundle.set(null);
      }
      this.loadFallback(runId, selection);
      return;
    }
    const projection = event.projection;
    const current = this.bundle();
    const previous = this.retained.get(runId);
    const version = BigInt(projection.run.state_version);
    if (current && version < BigInt(current.run.state_version)) {
      if (current.source === 'live') this.liveState.set('problem');
      return;
    }
    const signature = projectionSignature(projection);
    if (previous?.data.source === 'live' && version === BigInt(previous.data.run.state_version)) {
      this.liveState.set(signature === previous.signature ? 'valid' : 'problem');
      return;
    }
    const data: DisplayData = { ...projection, source: 'live' };
    this.retained.set(runId, { data, signature });
    this.restRequest?.abort();
    this.bundle.set(data);
    this.liveState.set('valid');
  }

  private loadFallback(runId: string, selection: AbortSignal, refresh = false): void {
    if (this.bundle()?.source === 'live' || !this.current(selection)) return;
    if (!refresh && this.restRequest && !this.restRequest.signal.aborted) return;
    this.restRequest?.abort();
    const controller = this.restRequest = new AbortController();
    const signal = AbortSignal.any([controller.signal, selection, AbortSignal.timeout(10_000)]);
    this.fallbackState.set('loading');
    void this.readRest(runId, signal).then((data) => {
      signal.throwIfAborted();
      if (!this.current(selection) || this.bundle()?.source === 'live') return;
      const previous = this.bundle();
      if (previous && (BigInt(data.run.state_version) < BigInt(previous.run.state_version)
          || (previous.containers && !data.containers) || (previous.vehicles && !data.vehicles))) {
        this.fallbackState.set('error');
        return;
      }
      const fallback: DisplayData = { ...data, source: 'rest' };
      this.retained.set(runId, { data: fallback });
      this.bundle.set(fallback);
      this.fallbackState.set('ready');
    }).catch(() => {
      if (this.current(selection) && !controller.signal.aborted) this.fallbackState.set('error');
    }).finally(() => {
      if (this.restRequest === controller) this.restRequest = undefined;
    });
  }

  private async readRest(runId: string, signal: AbortSignal): Promise<RestData> {
    // The existing REST resources are read separately. Bracket them with the committed run version.
    for (let attempt = 0; attempt < 2; attempt++) {
      const before = await this.api.run(runId, signal);
      const [containers, vehicles] = await Promise.allSettled([this.api.containers(runId, signal), this.api.vehicles(runId, signal)]);
      const after = await this.api.run(runId, signal);
      if (before.state_version !== after.state_version) continue;
      if (containers.status === 'rejected' && vehicles.status === 'rejected') throw new Error('No simulation entities available');
      return { run: after, containers: containers.status === 'fulfilled' ? containers.value : null,
        vehicles: vehicles.status === 'fulfilled' ? vehicles.value : null };
    }
    throw new Error('Simulation state changed while loading REST fallback');
  }

  private current(signal: AbortSignal): boolean {
    return !signal.aborted && this.session !== null && this.authorization() === this.session;
  }

  private cancelSelection(): void {
    this.selected?.abort();
    this.listener?.abort();
    this.restRequest?.abort();
    this.routeRequest?.abort();
    this.selected = this.listener = this.restRequest = this.routeRequest = undefined;
  }

  private cancelSession(): void {
    this.listRequest?.abort();
    this.cancelSelection();
  }
}
