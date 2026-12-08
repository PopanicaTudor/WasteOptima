import { ChangeDetectionStrategy, Component, ElementRef, signal, viewChild } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { Header } from '../header/header';
import { Sidebar } from '../sidebar/sidebar';

@Component({
  selector: 'app-root',
  imports: [Header, Sidebar, RouterOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(keydown.escape)': 'dismissNavigation()' },
  template: `
    <a class="skip-link" href="#continut" (click)="focusContent($event)">Sari la conținut</a>
    <app-header [navigationOpen]="navigationOpen()" (navigationToggled)="toggleNavigation()" />
    <app-sidebar [class.navigation-open]="navigationOpen()" (navigationSelected)="closeNavigation()" />
    <main id="continut" #content tabindex="-1">
      <div class="workspace">
        <router-outlet (activate)="closeNavigation()" />
      </div>
    </main>
  `,
  styleUrl: './app-shell.scss',
})
export class AppShell {
  protected readonly navigationOpen = signal(false);
  private readonly content = viewChild.required<ElementRef<HTMLElement>>('content');
  private readonly header = viewChild.required(Header);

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
      this.header().focusMenuButton();
    }
  }

  protected focusContent(event?: Event): void {
    event?.preventDefault();
    this.content().nativeElement.focus();
  }
}
