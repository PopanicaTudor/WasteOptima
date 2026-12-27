import {
  afterNextRender, ChangeDetectionStrategy, Component, computed, CUSTOM_ELEMENTS_SCHEMA, DestroyRef,
  effect, ElementRef, inject, InjectionToken, input, isDevMode, signal, untracked, viewChild,
} from '@angular/core';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { SimulationApi } from '../../../core/simulation/simulation-api.service';
import { runLabel } from '../../../core/simulation/simulation-display';
import {
  FRACTION_LABELS, FRACTION_OPTIONS, FractionFilter, RunVehicle, SimulationRun, VEHICLE_STATUSES,
} from '../../../core/simulation/simulation.models';
import { Icon } from '../icon/icon';
import { loadMapCenter } from './gis-map.config';
import { FILL_COLORS, RunMapData, formatFill, groupContainers, matchingContainers } from './gis-map.operations';
import { fetchPlatforms } from './gis-map.platforms';
import type { MapLayers } from './gis-map.runtime';
import { matchingVehicles } from './gis-map.vehicles';

export const GIS_MAP_LOADER = new InjectionToken<typeof import('./gis-map.runtime').initializeMap>('GIS map loader', {
  factory: () => async (...args) => (await import('./gis-map.runtime')).initializeMap(...args),
});

@Component({
  selector: 'app-gis-map',
  imports: [Icon],
  schemas: [CUSTOM_ELEMENTS_SCHEMA],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="surface" aria-label="Hartă">
      <h2 class="panel-heading"><app-icon name="map" />Hartă</h2>
      @if (operational()) {
        <div class="map-controls">
          <label>
            Simulare
            <select #runSelect [value]="selectedRunId()" (change)="selectRun(runSelect.value)"
                    [disabled]="runsState() === 'loading' || !runs().length">
              @if (!runs().length) {
                <option value="">{{ runsState() === 'loading' ? 'Se încarcă…' : 'Nicio simulare disponibilă' }}</option>
              }
              @for (run of runs(); track run.run_id) {
                <option [value]="run.run_id" [selected]="run.run_id === selectedRunId()">{{ runLabel(run) }}</option>
              }
            </select>
          </label>
          <label>
            Fracție
            <select #fractionSelect [value]="fraction()" (change)="selectFraction(fractionSelect.value)">
              @for (choice of fractions; track choice) {
                <option [value]="choice">{{ choice === 'all' ? 'Toate fracțiile' : fractionLabels[choice] }}</option>
              }
            </select>
          </label>
          <button type="button" (click)="refresh()" [disabled]="runsState() === 'loading'">Actualizează</button>
          <label class="vehicle-toggle">
            <input #vehicleToggle type="checkbox" [checked]="vehiclesVisible()"
                   (change)="vehiclesVisible.set(vehicleToggle.checked)">
            Afișează vehiculele
          </label>
        </div>
      }
      <div class="map-frame">
        @if (state() !== 'error') {
          <arcgis-map #map aria-label="Hartă interactivă a Sectorului 6">
            <arcgis-zoom slot="top-left"></arcgis-zoom>
          </arcgis-map>
        }
        @if (state() === 'loading') {
          <p role="status" class="map-message">Se încarcă harta Sectorului 6…</p>
        }
        @if (state() === 'error') {
          <p role="status" class="map-message">
            Harta nu s-a putut încărca. Verifică conexiunea, suportul WebGL și reîncarcă pagina.
          </p>
        }
      </div>
      @if (operational()) {
        <p role="status" class="map-layer-status operational-status">
          @if (runsState() === 'loading') {
            Se încarcă lista simulărilor…
          } @else if (runsState() === 'error') {
            Lista simulărilor nu s-a putut încărca.
          } @else if (!runs().length) {
            Nu există simulări disponibile.
          } @else if (containersState() === 'loading') {
            Se încarcă datele containerelor…
          } @else if (containersState() === 'error') {
            Datele containerelor nu s-au putut încărca.
          } @else if (runMap(); as data) {
            @if (data.platforms.length === 0) {
              0 platforme active · 0 containere. Simularea nu are containere.
            } @else {
              Platforme active: {{ data.platforms.length }} · Containere în filtru: {{ filteredCount() }}
              @if (filteredCount() === 0) { · Niciun container pentru fracția selectată. }
              @if (operationalLayerError()) { · Stratul operațional nu s-a putut afișa. }
            }
          }
        </p>
        <div class="map-legend" aria-label="Legendă pentru gradul de umplere">
          <strong>Grad de umplere</strong>
          <ul>
            <li><span [style.background]="colors.unavailable"></span>Fără date operaționale</li>
            @if (selectedRun(); as run) {
              @let threshold = run.threshold_basis_points;
              <li><span [style.background]="colors.low"></span>Sub {{ formatFill(threshold < 5000 ? threshold : 5000) }}</li>
              @if (threshold > 5000) {
                <li><span [style.background]="colors.medium"></span>50% până la sub {{ formatFill(threshold) }}</li>
              }
              @if (threshold < 10000) {
                <li><span [style.background]="colors.threshold"></span>Prag atins, de la {{ formatFill(threshold) }} până la sub 100%</li>
              }
              <li><span [style.background]="colors.full"></span>100% plin</li>
            }
          </ul>
        </div>
        @if (runsState() === 'ready' && selectedRunId()) {
          @let vehicles = runVehicles();
          <p role="status" class="map-layer-status operational-status vehicle-status">
            @if (vehicles === 'loading') {
              Se încarcă vehiculele…
            } @else if (vehicles === 'error') {
              Datele vehiculelor nu s-au putut încărca.
            } @else {
              Vehicule în filtru: {{ filteredVehicleCount() }} din {{ vehicles.length }}
              @if (!vehicles.length) { · Simularea nu are vehicule. }
              @else if (!vehiclesVisible()) { · Marcaje ascunse. }
              @if (vehicleLayerError()) { · Stratul de vehicule nu s-a putut afișa. }
            }
          </p>
        }
        @if (vehiclesVisible()) {
          <div class="map-legend vehicle-legend" aria-label="Legendă pentru starea vehiculelor">
            <strong>Starea vehiculelor</strong>
            <ul>
              @for (status of vehicleStatuses; track status.label) {
                <li><app-icon name="truck" [style.color]="status.color" />{{ status.label }}</li>
              }
            </ul>
          </div>
        }
      }
      @let count = platformState();
      @if (state() === 'ready') {
        <p role="status" class="map-layer-status">
          @if (count === 'loading') {
            Se încarcă platformele de referință…
          } @else if (count === 'error') {
            Platformele de referință nu s-au putut încărca.
          } @else if (count === 0) {
            0 platforme de referință disponibile.
          } @else {
            Platforme de referință încărcate: {{ count }}
          }
        </p>
        @if (boundaryUnavailable()) {
          <p role="status" class="map-layer-status">Limita administrativă nu este disponibilă.</p>
        }
      }
      <p class="map-credit">
        © Contribuitorii <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>
        @if (count !== 'loading' && count !== 'error' && count > 0) {
          <span> · Platforme: <a href="https://www.google.com/maps/d/viewer?mid=1PGwwADTVEvlrHSo3xCAkpeIQyBYJzGQ">Primăria Sectorului 6</a></span>
        }
      </p>
    </section>
  `,
  styleUrl: './gis-map.scss',
})
export class GisMap {
  readonly operational = input(false);
  protected readonly state = signal<'loading' | 'ready' | 'error'>('loading');
  protected readonly platformState = signal<number | 'loading' | 'error'>('loading');
  protected readonly boundaryUnavailable = signal(false);
  protected readonly fractions = FRACTION_OPTIONS;
  protected readonly fractionLabels = FRACTION_LABELS;
  protected readonly colors = FILL_COLORS;
  protected readonly formatFill = formatFill;
  protected readonly runLabel = runLabel;
  protected readonly runs = signal<SimulationRun[]>([]);
  protected readonly runsState = signal<'loading' | 'ready' | 'error'>('loading');
  protected readonly containersState = signal<'loading' | 'ready' | 'error'>('loading');
  protected readonly selectedRunId = signal('');
  protected readonly selectedRun = computed(() => this.runs().find((run) => run.run_id === this.selectedRunId()));
  protected readonly fraction = signal<FractionFilter>('all');
  protected readonly runMap = signal<RunMapData | null>(null);
  protected readonly filteredCount = computed(() => this.runMap()?.platforms.reduce(
    (count, platform) => count + matchingContainers(platform, this.fraction()).length, 0,
  ) ?? 0);
  protected readonly operationalLayerError = signal(false);
  protected readonly runVehicles = signal<RunVehicle[] | 'loading' | 'error'>('loading');
  protected readonly vehiclesVisible = signal(true);
  protected readonly vehicleStatuses = Object.values(VEHICLE_STATUSES);
  protected readonly filteredVehicleCount = computed(() => {
    const vehicles = this.runVehicles();
    return Array.isArray(vehicles) ? matchingVehicles(vehicles, this.fraction()).length : 0;
  });
  protected readonly vehicleLayerError = signal(false);
  private readonly layers = signal<MapLayers | null>(null);
  private runRequest?: AbortController;
  private readonly map = viewChild.required<ElementRef<ArcgisMap>>('map');
  private readonly initialize = inject(GIS_MAP_LOADER);
  private readonly destroyRef = inject(DestroyRef);
  private readonly api = inject(SimulationApi);

  constructor() {
    const controller = new AbortController();
    this.destroyRef.onDestroy(() => {
      controller.abort();
      this.runRequest?.abort();
    });
    afterNextRender(() => {
      void this.load(controller);
    });
    effect(() => {
      if (!this.operational()) return;
      const authorization = this.api.authorization();
      this.beginRunRequest().abort();
      this.runs.set([]);
      this.selectedRunId.set('');
      if (authorization?.role === 'operator') untracked(() => void this.refresh());
      else this.runsState.set('ready');
    });
    effect((onCleanup) => {
      const layers = this.layers();
      if (!this.operational() || !layers) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      const signal = AbortSignal.any([controller.signal, request.signal, AbortSignal.timeout(10_000)]);
      this.operationalLayerError.set(false);
      void layers.showOperations(this.runMap(), signal).catch(() => {
        if (!request.signal.aborted) this.operationalLayerError.set(true);
      });
    });
    effect(() => {
      if (this.operational()) this.layers()?.setFraction(this.fraction());
    });
    effect((onCleanup) => {
      const layers = this.layers();
      if (!this.operational() || !layers) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      const signal = AbortSignal.any([controller.signal, request.signal, AbortSignal.timeout(10_000)]);
      const data = this.runVehicles();
      this.vehicleLayerError.set(false);
      void layers.showVehicles(Array.isArray(data) ? data : [], signal).catch(() => {
        if (!request.signal.aborted) this.vehicleLayerError.set(true);
      });
    });
    effect(() => {
      if (this.operational()) this.layers()?.setVehiclesVisible(this.vehiclesVisible());
    });
  }

  protected async refresh(): Promise<void> {
    const request = this.beginRunRequest();
    this.runsState.set('loading');
    let runs: SimulationRun[];
    try {
      const signal = AbortSignal.any([request.signal, AbortSignal.timeout(10_000)]);
      runs = await this.api.runs(signal);
      signal.throwIfAborted();
    } catch {
      if (!request.signal.aborted) this.runsState.set('error');
      return;
    }

    this.runs.set(runs);
    const run = runs.find((option) => option.run_id === this.selectedRunId()) ?? runs[0];
    this.selectedRunId.set(run?.run_id ?? '');
    this.runsState.set('ready');
    if (run) await this.loadRunData(run, request.signal);
  }

  protected selectRun(id: string): void {
    const run = this.runs().find((candidate) => candidate.run_id === id);
    if (!run || id === this.selectedRunId()) return;
    this.selectedRunId.set(id);
    this.runsState.set('ready');
    void this.loadRunData(run, this.beginRunRequest().signal);
  }

  protected selectFraction(value: string): void {
    const fraction = FRACTION_OPTIONS.find((option) => option === value);
    if (fraction) this.fraction.set(fraction);
  }

  private beginRunRequest(): AbortController {
    this.runRequest?.abort();
    this.runRequest = new AbortController();
    this.runMap.set(null);
    this.containersState.set('loading');
    this.runVehicles.set('loading');
    return this.runRequest;
  }

  private async loadRunData(run: SimulationRun, signal: AbortSignal): Promise<void> {
    await Promise.all([this.loadContainers(run, signal), this.loadVehicles(run.run_id, signal)]);
  }

  private async loadVehicles(runId: string, signal: AbortSignal): Promise<void> {
    try {
      const request = AbortSignal.any([signal, AbortSignal.timeout(10_000)]);
      const vehicles = await this.api.vehicles(runId, request);
      request.throwIfAborted();
      this.runVehicles.set(vehicles);
    } catch {
      if (!signal.aborted) this.runVehicles.set('error');
    }
  }

  private async loadContainers(run: SimulationRun, signal: AbortSignal): Promise<void> {
    try {
      const request = AbortSignal.any([signal, AbortSignal.timeout(10_000)]);
      const rows = await this.api.containers(run.run_id, request);
      request.throwIfAborted();
      this.runMap.set({ platforms: groupContainers(rows, run.run_id), threshold: run.threshold_basis_points });
      this.containersState.set('ready');
    } catch {
      if (!signal.aborted) this.containersState.set('error');
    }
  }

  private async load(controller: AbortController): Promise<void> {
    const element = this.map().nativeElement;
    const baseUrl = element.ownerDocument.baseURI;
    const localAssets = isDevMode();
    const timeout = setTimeout(() => {
      controller.abort();
      this.state.set('error');
    }, 20_000);
    const clear = () => clearTimeout(timeout);
    controller.signal.addEventListener('abort', clear, { once: true });
    try {
      const center = await loadMapCenter(baseUrl, localAssets, controller.signal);
      controller.signal.throwIfAborted();
      const layers = await this.initialize(element, center, controller.signal, this.operational());
      controller.signal.throwIfAborted();
      this.layers.set(layers);
      this.state.set('ready');
      if (localAssets) void this.loadBoundary(layers, baseUrl, controller.signal);
      void this.loadPlatforms(layers, controller.signal);
    } catch {
      if (!controller.signal.aborted) {
        controller.abort();
        this.state.set('error');
      }
    } finally {
      clear();
      controller.signal.removeEventListener('abort', clear);
    }
  }

  private async loadBoundary(layers: MapLayers, baseUrl: string, signal: AbortSignal): Promise<void> {
    try {
      const url = new URL('gis-local/sector6_boundary.geojson', baseUrl).href;
      await layers.addBoundary(url, AbortSignal.any([signal, AbortSignal.timeout(8_000)]));
    } catch {
      if (!signal.aborted) this.boundaryUnavailable.set(true);
    }
  }

  private async loadPlatforms(layers: MapLayers, signal: AbortSignal): Promise<void> {
    const request = AbortSignal.any([signal, AbortSignal.timeout(10_000)]);
    try {
      const platforms = await fetchPlatforms(request);
      request.throwIfAborted();
      if (platforms.length) await layers.addPlatforms(platforms, request);
      if (!signal.aborted) this.platformState.set(platforms.length);
    } catch {
      if (!signal.aborted) this.platformState.set('error');
    }
  }
}
