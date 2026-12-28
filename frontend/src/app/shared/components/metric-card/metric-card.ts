import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { Icon, IconName } from '../icon/icon';

@Component({
  selector: 'app-metric-card',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <article class="surface">
      <div class="icon"><app-icon [name]="icon()" /></div>
      <h3>{{ label() }}</h3>
      <p>
        @if (value() === null) {
          <span aria-hidden="true">—</span>
          <span class="visually-hidden">Date indisponibile</span>
        } @else {
          {{ value() }}
        }
      </p>
    </article>
  `,
  styles: `
    :host { display: flex; min-inline-size: 0; }
    article { flex: 1; padding: 1rem; }
    .icon {
      display: grid;
      place-items: center;
      inline-size: 2.25rem;
      block-size: 2.25rem;
      margin-block-end: 0.7rem;
      border-radius: 0.6rem;
      --icon-bg: var(--accent-soft);
      background: var(--icon-bg);
      color: var(--accent);
      font-size: 1.17rem;
    }
    h3 { font-size: 0.875rem; line-height: 1.4; font-weight: 600; color: var(--muted); }
    p { margin-block-start: 0.15rem; font-size: 1.65rem; line-height: 1.2; font-weight: 650; }
  `,
})
export class MetricCard {
  readonly label = input.required<string>();
  readonly icon = input.required<IconName>();
  readonly value = input<number | null>(null);
}
