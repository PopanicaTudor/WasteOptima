import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Icon } from '../../shared/components/icon/icon';
import { PageHeader } from '../../shared/components/page-header/page-header';

@Component({
  imports: [RouterLink, PageHeader, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Pagină negăsită" description="Adresa accesată nu corespunde unei pagini din WasteOptima." />
    <a routerLink="/dashboard"><app-icon name="arrow-left" /> Înapoi la dashboard</a>
  `,
  styles: `
    a {
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      padding: 0.55rem 0.85rem;
      border: 1px solid var(--border);
      border-radius: 0.6rem;
      background: var(--surface);
      color: var(--accent-strong);
      font-weight: 650;
      text-decoration: none;
    }
    a:hover { background: var(--accent-soft); }
  `,
})
export class NotFound {}
