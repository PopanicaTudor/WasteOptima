import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { hasPageAccess, Role, roleHome } from '../../core/firebase/roles';
import { Icon, IconName } from '../../shared/components/icon/icon';

@Component({
  selector: 'app-sidebar',
  imports: [RouterLink, RouterLinkActive, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <nav id="primary-navigation" aria-label="Navigare principală">
      <a class="brand" [routerLink]="home()" (click)="select($event)">
        <img src="favicon.svg" alt="" width="40" height="40">
        <span><strong>WasteOptima</strong><small>Gestiunea deșeurilor urbane</small></span>
      </a>
      <ul>
        @for (item of visibleItems(); track item.path) {
          <li>
            <a class="nav-link" [routerLink]="item.path" routerLinkActive="active"
               [routerLinkActiveOptions]="{ exact: true }" ariaCurrentWhenActive="page"
               (click)="select($event)">
              <app-icon [name]="item.icon" />
              {{ item.label }}
            </a>
          </li>
        }
      </ul>
    </nav>
  `,
  styleUrl: './sidebar.scss',
})
export class Sidebar {
  readonly role = input.required<Role>();
  readonly navigationSelected = output<void>();
  protected readonly home = computed(() => roleHome(this.role()));
  protected readonly visibleItems = computed(() => this.items.filter((item) => hasPageAccess(this.role(), item.path.slice(1))));
  protected readonly items: readonly { label: string; path: string; icon: IconName }[] = [
    { label: 'Dashboard operațional', path: '/dashboard', icon: 'dashboard' },
    { label: 'Analiză urbană', path: '/urban-analysis', icon: 'map' },
    { label: 'Simulări și rezultate', path: '/simulations', icon: 'simulation' },
    { label: 'Istoric', path: '/history', icon: 'history' },
    { label: 'Administrare', path: '/administration', icon: 'settings' },
  ];

  protected select(event: MouseEvent): void {
    if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      this.navigationSelected.emit();
    }
  }
}
