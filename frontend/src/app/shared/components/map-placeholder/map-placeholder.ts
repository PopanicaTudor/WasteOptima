import { ChangeDetectionStrategy, Component } from '@angular/core';
import { Icon } from '../icon/icon';

@Component({
  selector: 'app-map-placeholder',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="surface" aria-label="Hartă">
      <h2 class="panel-heading"><app-icon name="map" />Hartă</h2>
      <div class="map-preview">
        <div class="map-message">
          <app-icon name="layers" />
          <strong>Hartă interactivă ArcGIS</strong>
          <p>Integrare planificată</p>
        </div>
      </div>
    </section>
  `,
  styles: `
    .surface { overflow: hidden; }
    .map-preview {
      display: grid;
      place-items: center;
      min-block-size: var(--map-height, clamp(19rem, 45vh, 30rem));
      padding: 1rem;
      background: #eaf0e9 url('/map-placeholder.svg') center / cover no-repeat;
    }
    .map-message {
      display: grid;
      justify-items: center;
      padding: 1.1rem 1.35rem;
      border: 1px solid var(--border);
      border-radius: var(--radius);
      background: var(--surface);
      box-shadow: 0 4px 24px rgb(32 65 46 / 10%);
      text-align: center;
    }
    app-icon[name='layers'] { font-size: 1.45rem; color: var(--accent); margin-block-end: 0.5rem; }
    p { margin-block-start: 0.2rem; color: var(--muted); font-size: 0.82rem; }
  `,
})
export class MapPlaceholder {}
