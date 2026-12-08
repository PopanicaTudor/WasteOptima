import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [PageHeader, EmptyState],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Istoric"
      description="Evidența operațiunilor de colectare finalizate." />

    <section class="surface" aria-labelledby="collection-history">
      <h2 class="panel-heading" id="collection-history">Operațiuni de colectare</h2>
      <app-empty-state icon="history" title="Momentan nu există înregistrări"
                       description="Operațiunile vor fi afișate aici după implementarea colectării simulate." />
    </section>
  `,
})
export class History {}
