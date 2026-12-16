import {
  afterNextRender, ChangeDetectionStrategy, Component, CUSTOM_ELEMENTS_SCHEMA, DestroyRef,
  ElementRef, inject, InjectionToken, isDevMode, signal, viewChild,
} from '@angular/core';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { Icon } from '../icon/icon';
import { loadMapCenter } from './gis-map.config';
import { fetchPlatforms } from './gis-map.platforms';
import type { MapLayers } from './gis-map.runtime';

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
  protected readonly state = signal<'loading' | 'ready' | 'error'>('loading');
  protected readonly platformState = signal<number | 'loading' | 'error'>('loading');
  protected readonly boundaryUnavailable = signal(false);
  private readonly map = viewChild.required<ElementRef<ArcgisMap>>('map');
  private readonly initialize = inject(GIS_MAP_LOADER);
  private readonly destroyRef = inject(DestroyRef);

  constructor() {
    const controller = new AbortController();
    this.destroyRef.onDestroy(() => controller.abort());
    afterNextRender(() => void this.load(controller));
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
      const layers = await this.initialize(element, center, controller.signal);
      controller.signal.throwIfAborted();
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
