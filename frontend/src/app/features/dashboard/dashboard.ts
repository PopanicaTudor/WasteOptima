import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { DashboardRunState } from '../../core/simulation/dashboard-run.state';
import { RUN_STATUS_LABELS } from '../../core/simulation/realtime-projection';
import { formatRunTime } from '../../core/simulation/simulation-display';
import { FRACTION_LABELS } from '../../core/simulation/simulation.models';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { Icon } from '../../shared/components/icon/icon';
import { GisMap } from '../../shared/components/gis-map/gis-map';
import { formatFill } from '../../shared/components/gis-map/gis-map.operations';
import { MetricCard } from '../../shared/components/metric-card/metric-card';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, MetricCard, GisMap, EmptyState, Icon],
  providers: [DashboardRunState],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Dashboard operațional"
      description="Situația containerelor, a vehiculelor și a operațiunilor de colectare." />

    <p class="run-state" role="status">
      {{ dataStateLabels[dashboard.state()] }} · {{ connectionLabels[dashboard.connection()] }}
      @if (dashboard.run(); as run) {
        · {{ statusLabel(run.status) }}
        @if (dashboard.data(); as data) { · Timp simulat: {{ formatRunTime(data.run.simulated_at) }} }
      }
    </p>

    <section aria-labelledby="operational-metrics">
      <h2 id="operational-metrics" class="visually-hidden">Indicatori operaționali</h2>
      <div class="metrics">
        @let data = dashboard.data();
        @let metrics = live()?.metrics;
        <app-metric-card label="Containere" icon="container" [value]="metrics?.container_count ?? data?.containers?.length ?? null" />
        <app-metric-card label="Vehicule" icon="truck" [value]="metrics?.vehicle_count ?? data?.vehicles?.length ?? null" />
        <app-metric-card label="Alerte active" icon="alert" [value]="metrics?.active_alert_count ?? null" />
        <app-metric-card label="Containere pline" icon="container" [value]="metrics?.full_container_count ?? null" />
        <app-metric-card label="Operațiuni de colectare" icon="collection" />
      </div>
    </section>

    <div class="dashboard-grid">
      <app-gis-map [operational]="true" />
      <section class="surface activity" aria-labelledby="threshold-alerts">
        <h2 class="panel-heading" id="threshold-alerts"><app-icon name="alert" />Alerte active de umplere</h2>
        @if (alerts().length) {
          <ul class="alerts">
            @for (alert of alerts(); track alert.container_id) {
              <li>
                <strong>{{ alert.platform }}</strong>
                <p title="{{ alert.container_id }}">Container {{ alert.container_id.slice(0, 8) }} · {{ fractionLabels[alert.fraction_code] }}</p>
                <p>Umplere {{ formatFill(alert.fill_basis_points) }} · {{ formatRunTime(alert.last_simulated_at) }}</p>
              </li>
            }
          </ul>
        } @else if (live()) {
          <app-empty-state icon="alert" title="Nu există alerte active"
                           description="Proiecția afișată nu conține containere care au atins pragul." />
        } @else {
          <app-empty-state icon="alert" title="Alerte indisponibile"
                           description="Alertele apar când proiecția Firebase a simulării este disponibilă." />
        }
      </section>
    </div>
  `,
  styles: `
    .metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.85rem; }
    .dashboard-grid { display: grid; gap: 1rem; margin-block-start: 1.25rem; }
    .run-state { margin-block-end: 0.75rem; color: var(--muted); font-size: 0.9rem; }
    .activity { display: flex; flex-direction: column; }
    app-empty-state { flex: 1; }
    .alerts { list-style: none; margin: 0; padding: 0 1.1rem; }
    .alerts li { padding: 0.8rem 0; }
    .alerts li + li { border-block-start: 1px solid var(--border); }
    .alerts p { font-size: 0.85rem; color: var(--muted); }

    @container workspace (min-width: 38rem) {
      .metrics { grid-template-columns: repeat(5, minmax(0, 1fr)); }
    }
    @container workspace (min-width: 46rem) {
      .dashboard-grid { grid-template-columns: minmax(0, 2.2fr) minmax(14rem, 1fr); }
    }
  `,
})
export class Dashboard {
  protected readonly dashboard = inject(DashboardRunState);
  protected readonly fractionLabels = FRACTION_LABELS;
  protected readonly formatFill = formatFill;
  protected readonly formatRunTime = formatRunTime;
  protected readonly dataStateLabels = {
    live: 'Date în timp real (RTDB)', rest: 'Date REST', stale: 'Ultimele date disponibile · neactualizate',
    loading: 'Se încarcă datele simulării…', error: 'Datele simulării nu sunt disponibile', unselected: 'Nicio simulare selectată',
  };
  protected readonly connectionLabels = {
    connected: 'RTDB conectat', disconnected: 'RTDB deconectat', loading: 'Se verifică RTDB…',
    error: 'Conexiune RTDB indisponibilă', 'configuration-error': 'RTDB neconfigurat',
  };
  protected readonly live = computed(() => {
    const data = this.dashboard.data();
    return data?.source === 'live' ? data : null;
  });
  protected readonly alerts = computed(() => {
    const live = this.live();
    if (!live) return [];
    const containers = new Map(live.containers.map((item) => [item.container_id, item]));
    return live.alerts.map((alert) => {
      const container = containers.get(alert.container_id);
      return { ...alert, platform: container?.platform_label?.trim() || (container?.reference_platform_id
        ? `Platformă #${container.reference_platform_id}` : `Platformă ${alert.run_platform_id.slice(0, 8)}`) };
    });
  });

  protected statusLabel(value: string): string {
    return Object.hasOwn(RUN_STATUS_LABELS, value) ? RUN_STATUS_LABELS[value as keyof typeof RUN_STATUS_LABELS] : 'Stare necunoscută';
  }
}
