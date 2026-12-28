import {
  afterNextRender, ChangeDetectionStrategy, Component, computed, CUSTOM_ELEMENTS_SCHEMA, DestroyRef,
  effect, ElementRef, inject, InjectionToken, input, isDevMode, signal, viewChild,
} from '@angular/core';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { DashboardRunState } from '../../../core/simulation/dashboard-run.state';
import { runLabel } from '../../../core/simulation/simulation-display';
import {
  FRACTION_LABELS, FRACTION_OPTIONS, FractionFilter, hasStopLocation, ROUTE_STATUS_LABELS, RunRoute, VEHICLE_STATUSES,
} from '../../../core/simulation/simulation.models';
import { Icon } from '../icon/icon';
import { loadMapCenter } from './gis-map.config';
import { FILL_COLORS, formatFill, groupContainers, matchingContainers } from './gis-map.operations';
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
            <select #runSelect [value]="selectedRunId()" (change)="dashboard?.selectRun(runSelect.value)"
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
          <button type="button" (click)="dashboard?.refresh()" [disabled]="runsState() === 'loading'">Actualizează</button>
          <label class="vehicle-toggle">
            <input #vehicleToggle type="checkbox" [checked]="vehiclesVisible()"
                   (change)="vehiclesVisible.set(vehicleToggle.checked)">
            Afișează vehiculele
          </label>
          <label class="vehicle-toggle">
            <input #routeToggle type="checkbox" [checked]="routesVisible()" (change)="routesVisible.set(routeToggle.checked)">
            Afișează traseele
          </label>
          @if (routesVisible() && fractionRoutes().length > 1) {
            <label>
              Traseu
              <select #routeSelect class="route-select" (change)="selectRoute(routeSelect.value)">
                <option value="" [selected]="!selectedRouteId()">Toate traseele</option>
                @for (route of fractionRoutes(); track route.route_id) {
                  <option [value]="route.route_id" [selected]="selectedRouteId() === route.route_id">{{ routeLabel(route) }}</option>
                }
              </select>
            </label>
          }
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
            }
          }
        </p>
        @if (layerError()) {
          <p role="status" class="map-layer-status">Straturile operaționale nu s-au putut actualiza.</p>
        }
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
        @if (selectedRunId()) {
          <p role="status" class="map-layer-status operational-status route-status">
            @if (routesState() === 'loading') {
              Se încarcă traseele din REST…
            } @else if (routesState() === 'error') {
              Traseele nu s-au putut încărca din REST. Încearcă din nou cu Actualizează.
            } @else if (routeLayerError()) {
              Straturile de trasee nu s-au putut afișa.
            } @else if (!routes().length) {
              Simularea nu are trasee salvate.
            } @else if (!filteredRoutes().length) {
              Niciun traseu pentru filtrele selectate.
            } @else {
              Trasee în filtru: {{ filteredRoutes().length }} din {{ routes().length }} · Opriri pe hartă: {{ mappedStopCount() }} din {{ stopCount() }}
              @if (mappedStopCount() < stopCount()) { · Opririle fără coordonate sunt omise. }
              @if (!routesVisible()) { · Straturi ascunse. }
              · Date REST
            }
          </p>
          @if (routesVisible() && filteredRoutes().length && !routeLayerError()) {
            <div class="map-legend route-legend" aria-label="Legendă pentru starea traseelor">
              <strong>Starea traseelor</strong>
              <ul>
                @for (status of routeStatuses; track status[0]) {
                  <li><span [attr.data-status]="status[0]"></span>{{ status[1] }}</li>
                }
              </ul>
            </div>
          }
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
  protected readonly dashboard = inject(DashboardRunState, { optional: true });
  protected readonly runs = computed(() => this.dashboard?.runs() ?? []);
  protected readonly runsState = computed(() => this.dashboard?.runsState() ?? 'ready');
  protected readonly selectedRunId = computed(() => this.dashboard?.selectedRunId() ?? '');
  protected readonly selectedRun = computed(() => this.dashboard?.run());
  protected readonly fraction = signal<FractionFilter>('all');
  protected readonly runMap = computed(() => {
    const data = this.dashboard?.data();
    return data?.containers ? { platforms: groupContainers(data.containers, data.run.run_id),
      threshold: data.run.threshold_basis_points } : null;
  });
  protected readonly containersState = computed(() => this.runMap() ? 'ready' : this.missingDataState());
  protected readonly filteredCount = computed(() => this.runMap()?.platforms.reduce(
    (count, platform) => count + matchingContainers(platform, this.fraction()).length, 0,
  ) ?? 0);
  protected readonly runVehicles = computed(() => this.dashboard?.data()?.vehicles ?? this.missingDataState());
  protected readonly vehiclesVisible = signal(true);
  protected readonly routesVisible = signal(true);
  protected readonly routes = computed(() => this.dashboard?.routes() ?? []);
  protected readonly routesState = computed(() => this.dashboard?.routesState() ?? 'ready');
  protected readonly routeStatuses = Object.entries(ROUTE_STATUS_LABELS);
  private readonly routeSelection = signal<{ run: string; routeId: string } | null>(null);
  protected readonly fractionRoutes = computed(() => {
    const fraction = this.fraction();
    return this.routes().filter((route) => fraction === 'all' || route.fraction_code === fraction);
  });
  protected readonly selectedRouteId = computed(() => {
    const selected = this.routeSelection();
    return selected && selected.run === this.selectedRunId() && this.fractionRoutes().some((route) => route.route_id === selected.routeId)
      ? selected.routeId : '';
  });
  protected readonly filteredRoutes = computed(() => {
    const id = this.selectedRouteId();
    return id ? this.fractionRoutes().filter((route) => route.route_id === id) : this.fractionRoutes();
  });
  private readonly filteredStops = computed(() => this.filteredRoutes().flatMap((route) => route.stops));
  protected readonly stopCount = computed(() => this.filteredStops().length);
  protected readonly mappedStopCount = computed(() => this.filteredStops().filter(hasStopLocation).length);
  protected readonly routeLayerError = signal(false);
  protected readonly vehicleStatuses = Object.values(VEHICLE_STATUSES);
  protected readonly filteredVehicleCount = computed(() => {
    const vehicles = this.runVehicles();
    return Array.isArray(vehicles) ? matchingVehicles(vehicles, this.fraction()).length : 0;
  });
  protected readonly layerError = signal(false);
  private readonly layers = signal<MapLayers | null>(null);
  private readonly map = viewChild.required<ElementRef<ArcgisMap>>('map');
  private readonly initialize = inject(GIS_MAP_LOADER);
  private readonly destroyRef = inject(DestroyRef);

  constructor() {
    const controller = new AbortController();
    this.destroyRef.onDestroy(() => controller.abort());
    afterNextRender(() => void this.load(controller));
    effect((onCleanup) => {
      const layers = this.layers();
      if (!this.operational() || !layers) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      const signal = AbortSignal.any([controller.signal, request.signal, AbortSignal.timeout(10_000)]);
      const data = this.dashboard?.data();
      this.layerError.set(false);
      void layers.showRun(this.selectedRunId(), this.runMap(), data?.vehicles ?? [], signal).catch(() => {
        if (!request.signal.aborted) this.layerError.set(true);
      });
    });
    effect(() => {
      if (this.operational()) this.layers()?.setFraction(this.fraction());
    });
    effect(() => {
      if (this.operational()) this.layers()?.setVehiclesVisible(this.vehiclesVisible());
    });
    effect((onCleanup) => {
      const layers = this.layers();
      if (!this.operational() || !layers) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      const signal = AbortSignal.any([controller.signal, request.signal, AbortSignal.timeout(10_000)]);
      this.routeLayerError.set(false);
      void layers.showRoutes(this.routes(), signal).catch(() => {
        if (!request.signal.aborted) this.routeLayerError.set(true);
      });
    });
    effect(() => {
      if (this.operational()) this.layers()?.setRouteFilter({
        fraction: this.fraction(), routeId: this.selectedRouteId(), visible: this.routesVisible(),
      });
    });
  }

  protected selectFraction(value: string): void {
    const fraction = FRACTION_OPTIONS.find((option) => option === value);
    if (fraction) this.fraction.set(fraction);
  }

  protected selectRoute(routeId: string): void {
    this.routeSelection.set({ run: this.selectedRunId(), routeId });
  }

  protected routeLabel(route: RunRoute): string {
    return `${route.vehicle_logical_key || route.vehicle_id.slice(0, 8)} · ${ROUTE_STATUS_LABELS[route.status]} · ${route.route_id.slice(0, 8)}`;
  }

  private missingDataState(): 'loading' | 'error' {
    return this.dashboard?.data() || this.dashboard?.state() === 'error' ? 'error' : 'loading';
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
