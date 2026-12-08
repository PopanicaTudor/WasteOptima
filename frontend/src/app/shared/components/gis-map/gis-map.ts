import {
  afterNextRender, ChangeDetectionStrategy, Component, CUSTOM_ELEMENTS_SCHEMA, DestroyRef,
  ElementRef, inject, InjectionToken, isDevMode, signal, viewChild,
} from '@angular/core';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { Icon } from '../icon/icon';
import { loadMapCenter } from './gis-map.config';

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
      <p class="map-credit">© Contribuitorii <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a></p>
    </section>
  `,
  styleUrl: './gis-map.scss',
})
export class GisMap {
  protected readonly state = signal<'loading' | 'ready' | 'error'>('loading');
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
    const timeout = setTimeout(() => {
      controller.abort();
      this.state.set('error');
    }, 20_000);
    const clear = () => clearTimeout(timeout);
    controller.signal.addEventListener('abort', clear, { once: true });
    try {
      const center = await loadMapCenter(element.ownerDocument.baseURI, isDevMode(), controller.signal);
      controller.signal.throwIfAborted();
      await this.initialize(element, center, controller.signal);
      if (!controller.signal.aborted) this.state.set('ready');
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
}
