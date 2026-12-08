import { ChangeDetectionStrategy, Component } from '@angular/core';
import { MapPlaceholder } from '../../shared/components/map-placeholder/map-placeholder';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, MapPlaceholder],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Analiză urbană"
      description="Analizele GIS planificate vor evalua acoperirea serviciului de colectare în Sectorul 6." />

    <div class="analysis-grid">
      <app-map-placeholder />
      <section class="surface" aria-labelledby="planned-analyses">
        <h2 class="panel-heading" id="planned-analyses">Analize planificate</h2>
        <dl>
          <div>
            <dt>Distribuția populației</dt>
            <dd>Estimarea populației din zonele arondate platformelor.</dd>
          </div>
          <div>
            <dt>Acoperire geografică</dt>
            <dd>Evaluarea accesului la platformele de colectare.</dd>
          </div>
          <div>
            <dt>Zone insuficient deservite</dt>
            <dd>Identificarea zonelor unde accesul la colectare poate fi îmbunătățit.</dd>
          </div>
        </dl>
      </section>
    </div>
  `,
  styles: `
    .analysis-grid { display: grid; align-items: start; gap: 1rem; }
    dl { margin: 0; padding: 0.1rem 1.15rem; }
    dl div { padding-block: 0.8rem; }
    dl div + div { border-block-start: 1px solid var(--border); }
    dt { font-size: 0.925rem; font-weight: 680; }
    dd { margin: 0.2rem 0 0; color: var(--muted); font-size: 0.875rem; }

    @container workspace (min-width: 46rem) {
      .analysis-grid { grid-template-columns: minmax(0, 2.2fr) minmax(14rem, 1fr); }
    }
  `,
})
export class UrbanAnalysis {}
