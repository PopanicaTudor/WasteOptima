import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, EmptyState],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Administrare"
      description="Spațiu rezervat configurării simulărilor și gestionării accesului." />

    <div class="feature-grid">
      <section class="surface" aria-labelledby="simulation-parameters">
        <h2 class="panel-heading" id="simulation-parameters">Parametrii simulării</h2>
        <app-empty-state icon="settings" title="Configurare indisponibilă"
                         description="Setările vor fi disponibile odată cu modulul de simulare." />
      </section>
      <section class="surface" aria-labelledby="user-roles">
        <h2 class="panel-heading" id="user-roles">Rolurile utilizatorilor</h2>
        <app-empty-state icon="users" title="Gestionarea accesului este planificată"
                         description="Rolurile vor fi configurate după integrarea autentificării." />
      </section>
    </div>
  `,
})
export class Administration {}
