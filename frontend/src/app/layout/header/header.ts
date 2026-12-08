import { ChangeDetectionStrategy, Component, ElementRef, input, output, viewChild } from '@angular/core';
import { Icon } from '../../shared/components/icon/icon';

@Component({
  selector: 'app-header',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <div class="mobile-brand">
        <button type="button" #menuButton (click)="navigationToggled.emit()"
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
    </header>
  `,
  styleUrl: './header.scss',
})
export class Header {
  readonly navigationOpen = input.required<boolean>();
  readonly navigationToggled = output<void>();
  private readonly menuButton = viewChild.required<ElementRef<HTMLButtonElement>>('menuButton');

  focusMenuButton(): void {
    this.menuButton().nativeElement.focus();
  }
}
