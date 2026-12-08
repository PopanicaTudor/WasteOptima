import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { Icon, IconName } from '../icon/icon';

@Component({
  selector: 'app-empty-state',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span class="icon"><app-icon [name]="icon()" /></span>
    <p class="title">{{ title() }}</p>
    <p class="description">{{ description() }}</p>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      justify-content: center;
      align-items: center;
      min-block-size: 11rem;
      padding: 1.35rem;
      text-align: center;
    }
    .icon {
      display: grid;
      place-items: center;
      inline-size: 2.5rem;
      block-size: 2.5rem;
      margin-block-end: 0.7rem;
      border: 1px solid var(--border);
      border-radius: 0.65rem;
      background: var(--canvas);
      color: var(--accent);
      font-size: 1.25rem;
    }
    .title { font-size: 0.95rem; font-weight: 680; }
    .description { max-inline-size: 34ch; margin-block-start: 0.3rem; color: var(--muted); font-size: 0.875rem; }
  `,
})
export class EmptyState {
  readonly icon = input.required<IconName>();
  readonly title = input.required<string>();
  readonly description = input.required<string>();
}
