import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { Icon } from '../../shared/components/icon/icon';
import { MapPlaceholder } from '../../shared/components/map-placeholder/map-placeholder';
import { MetricCard } from '../../shared/components/metric-card/metric-card';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, MetricCard, MapPlaceholder, EmptyState, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Dashboard operațional"
      description="Situația containerelor, a vehiculelor și a operațiunilor de colectare." />

    <section aria-labelledby="operational-metrics">
      <h2 id="operational-metrics" class="visually-hidden">Indicatori operaționali</h2>
      <div class="metrics">
        <app-metric-card label="Containere" icon="container" />
        <app-metric-card label="Vehicule" icon="truck" />
        <app-metric-card label="Alerte" icon="alert" />
        <app-metric-card label="Operațiuni de colectare" icon="collection" />
      </div>
    </section>

    <div class="dashboard-grid">
      <app-map-placeholder />
      <section class="surface activity" aria-labelledby="recent-activity">
        <h2 class="panel-heading" id="recent-activity"><app-icon name="activity" />Activitate recentă</h2>
        <app-empty-state icon="history" title="Momentan nu există activitate"
                         description="Evenimentele vor apărea aici după activarea monitorizării." />
      </section>
    </div>
  `,
  styles: `
    .metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.85rem; }
    .dashboard-grid { display: grid; gap: 1rem; margin-block-start: 1.25rem; }
    .activity { display: flex; flex-direction: column; }
    app-empty-state { flex: 1; }

    @container workspace (min-width: 38rem) {
      .metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    }
    @container workspace (min-width: 46rem) {
      .dashboard-grid { grid-template-columns: minmax(0, 2.2fr) minmax(14rem, 1fr); }
    }
  `,
})
export class Dashboard {}
