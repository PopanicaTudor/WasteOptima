import { ChangeDetectionStrategy, Component, ElementRef, inject, input, output, signal, viewChild } from '@angular/core';
import { FirebaseService } from '../../core/firebase/firebase.service';
import { Role, ROLE_LABELS } from '../../core/firebase/roles';
import { Icon } from '../../shared/components/icon/icon';

@Component({
  selector: 'app-header',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <div class="mobile-brand">
        <button class="menu-toggle" type="button" #menuButton (click)="navigationToggled.emit()"
                aria-controls="primary-navigation" [attr.aria-expanded]="navigationOpen()"
                [attr.aria-label]="navigationOpen() ? 'Închide meniul' : 'Deschide meniul'">
          <app-icon [name]="navigationOpen() ? 'close' : 'menu'" />
        </button>
        <strong>WasteOptima</strong>
      </div>
      <div class="location">
        <app-icon name="location" />
        <span>Sectorul 6<span class="city">, București</span></span>
      </div>
      <div class="account">
        <div class="identity">
          <strong>{{ email() }}</strong>
          <span>{{ roleLabels[role()] }}</span>
        </div>
        <button class="logout" type="button" [disabled]="loggingOut()" (click)="logout()">
          {{ loggingOut() ? 'Se deconectează…' : 'Deconectare' }}
        </button>
      </div>
    </header>
    @if (logoutFailed()) {
      <p class="logout-error" role="alert">Deconectarea nu a reușit. Încearcă din nou.</p>
    }
  `,
  styleUrl: './header.scss',
})
export class Header {
  readonly navigationOpen = input.required<boolean>();
  readonly email = input.required<string>();
  readonly role = input.required<Role>();
  readonly navigationToggled = output<void>();
  private readonly firebase = inject(FirebaseService);
  private readonly menuButton = viewChild.required<ElementRef<HTMLButtonElement>>('menuButton');
  protected readonly roleLabels = ROLE_LABELS;
  protected readonly loggingOut = signal(false);
  protected readonly logoutFailed = signal(false);

  protected async logout(): Promise<void> {
    if (this.loggingOut()) return;
    this.loggingOut.set(true);
    this.logoutFailed.set(false);
    try {
      await this.firebase.logout();
    } catch {
      this.logoutFailed.set(true);
    } finally {
      this.loggingOut.set(false);
    }
  }

  focusMenuButton(): void {
    this.menuButton().nativeElement.focus();
  }
}
