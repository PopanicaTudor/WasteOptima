import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, EmptyState],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Simulări și rezultate"
      description="Spațiu dedicat simulării colectării și comparării strategiilor." />

    <div class="feature-grid">
      <section class="surface" aria-labelledby="scenario-setup">
        <h2 class="panel-heading" id="scenario-setup">Configurarea scenariilor</h2>
        <app-empty-state icon="settings" title="Configurare planificată"
                         description="Parametrii scenariilor vor fi disponibili odată cu modulul de simulare." />
      </section>
      <section class="surface" aria-labelledby="comparative-results">
        <h2 class="panel-heading" id="comparative-results">Rezultate comparative</h2>
        <app-empty-state icon="simulation" title="Rezultate indisponibile"
                         description="Aici vor fi comparate colectarea tradițională și colectarea optimizată." />
      </section>
    </div>
  `,
})
export class Simulations {}
