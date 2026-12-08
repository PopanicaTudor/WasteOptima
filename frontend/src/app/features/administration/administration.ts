import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { FirebaseService } from '../../core/firebase/firebase.service';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, EmptyState],
  providers: [FirebaseService],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Administrare"
      description="Spațiu rezervat configurării simulărilor și gestionării accesului." />

    <p class="firebase-status" role="status">Firebase RTDB · {{ firebaseStatus() }}</p>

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
  styles: `
    .firebase-status {
      margin-block: 0 1rem;
      color: var(--muted);
      font-size: 0.875rem;
    }
  `,
})
export class Administration {
  private readonly firebase = inject(FirebaseService);

  protected readonly firebaseStatus = computed(() => ({
    loading: 'Se verifică conexiunea',
    connected: 'Conectată',
    disconnected: 'Deconectată',
    'configuration-error': 'Verifică fișierul local de configurare Firebase',
    error: 'Starea conexiunii este indisponibilă',
  })[this.firebase.connectionState()]);
}
