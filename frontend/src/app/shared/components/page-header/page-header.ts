import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'app-page-header',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <h1>{{ title() }}</h1>
      <p>{{ description() }}</p>
    </header>
  `,
  styles: `
    header { margin-block-end: 1.5rem; }
    h1 { font-size: clamp(1.7rem, 3.2vw, 2.45rem); letter-spacing: -0.045em; line-height: 1.15; }
    p { margin-block-start: 0.5rem; color: var(--muted); font-size: 0.95rem; max-inline-size: 65ch; }
  `,
})
export class PageHeader {
  readonly title = input.required<string>();
  readonly description = input.required<string>();
}
