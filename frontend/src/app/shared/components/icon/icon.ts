import { ChangeDetectionStrategy, Component, input } from '@angular/core';

export type IconName =
  | 'dashboard' | 'map' | 'simulation' | 'history' | 'settings'
  | 'container' | 'truck' | 'alert' | 'collection' | 'location'
  | 'menu' | 'close' | 'activity' | 'layers' | 'users' | 'arrow-left';

@Component({
  selector: 'app-icon',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './icon.html',
  styles: `
    :host { display: inline-flex; flex: none; inline-size: 1em; block-size: 1em; }
    svg { inline-size: 100%; block-size: 100%; }
  `,
})
export class Icon {
  readonly name = input.required<IconName>();
}
