import { ChangeDetectionStrategy, Component, computed, effect, ElementRef, inject, signal, viewChild } from '@angular/core';
import { Router, RouterOutlet } from '@angular/router';
import { FirebaseService } from '../../core/firebase/firebase.service';
import { hasPageAccess, roleHome } from '../../core/firebase/roles';
import { Header } from '../header/header';
import { Sidebar } from '../sidebar/sidebar';

@Component({
  selector: 'app-root',
  imports: [Header, Sidebar, RouterOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(keydown.escape)': 'dismissNavigation()', '[class.public-shell]': '!account()' },
  template: `
    <a class="skip-link" href="#continut" (click)="focusContent($event)">Sari la conținut</a>
    @if (account(); as account) {
      <app-header [navigationOpen]="navigationOpen()" [email]="account.user.email ?? ''" [role]="account.role"
                  (navigationToggled)="toggleNavigation()" />
      <app-sidebar [class.navigation-open]="navigationOpen()" [role]="account.role"
                   (navigationSelected)="closeNavigation()" />
    }
    <main id="continut" #content tabindex="-1">
      @if (session().status === 'loading' && routePath() !== 'login') {
        <p class="session-loading" role="status">Se verifică sesiunea…</p>
      }
      <div class="workspace" [hidden]="routePath() !== null && routePath() !== 'login' && !account()">
        <router-outlet (activate)="closeNavigation()" />
      </div>
    </main>
  `,
  styleUrl: './app-shell.scss',
})
export class AppShell {
  private readonly router = inject(Router);
  protected readonly session = inject(FirebaseService).sessionState;
  protected readonly routePath = computed(() => {
    this.router.lastSuccessfulNavigation();
    return this.router.routerState.snapshot.root.firstChild?.routeConfig?.path ?? null;
  });
  protected readonly account = computed(() => {
    const state = this.session();
    const path = this.routePath();
    return state.status === 'authenticated' && path && (path === '**' || hasPageAccess(state.role, path)) ? state : null;
  });
  protected readonly navigationOpen = signal(false);
  private readonly content = viewChild.required<ElementRef<HTMLElement>>('content');
  private readonly header = viewChild(Header);

  constructor() {
    effect(() => {
      const state = this.session();
      const path = this.routePath();
      if (this.router.currentNavigation() || !path || state.status === 'loading') return;
      if (state.status === 'authenticated') {
        if (!this.account()) void this.router.navigateByUrl(roleHome(state.role), { replaceUrl: true });
      } else if (path !== 'login') {
        void this.router.navigateByUrl('/login', { replaceUrl: true });
      }
    });
  }

  protected toggleNavigation(): void {
    this.navigationOpen.update((open) => !open);
  }

  protected closeNavigation(): void {
    if (this.navigationOpen()) {
      this.navigationOpen.set(false);
      this.focusContent();
    }
  }

  protected dismissNavigation(): void {
    if (this.navigationOpen()) {
      this.navigationOpen.set(false);
      this.header()?.focusMenuButton();
    }
  }

  protected focusContent(event?: Event): void {
    event?.preventDefault();
    this.content().nativeElement.focus();
  }
}
