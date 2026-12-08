import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { routes } from '../../app.routes';
import { AppShell } from './app-shell';

describe('AppShell', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [AppShell], providers: [provideRouter(routes)] });
  });

  it('renders the main navigation and marks the active link', async () => {
    const fixture = TestBed.createComponent(AppShell);
    await fixture.whenStable();
    await TestBed.inject(Router).navigateByUrl('/history');
    await fixture.whenStable();

    const shell: HTMLElement = fixture.nativeElement;
    const navigation = shell.querySelector('nav[aria-label="Navigare principală"]');
    const links = Array.from(navigation?.querySelectorAll<HTMLAnchorElement>('.nav-link') ?? []);

    expect(links.map((link) => link.textContent?.trim())).toEqual([
      'Dashboard operațional', 'Analiză urbană', 'Simulări și rezultate', 'Istoric', 'Administrare',
    ]);
    expect(navigation?.querySelector('[aria-current="page"]')?.getAttribute('href')).toBe('/history');
    expect(shell.querySelector('main h1')?.textContent).toBe('Istoric');
  });

  it('opens the mobile navigation and returns focus to the toggle on Escape', async () => {
    const fixture = TestBed.createComponent(AppShell);
    await fixture.whenStable();

    const shell: HTMLElement = fixture.nativeElement;
    const toggle = shell.querySelector<HTMLButtonElement>('button[aria-controls="primary-navigation"]')!;
    expect(toggle.getAttribute('aria-expanded')).toBe('false');

    toggle.click();
    await fixture.whenStable();
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(shell.querySelector('app-sidebar')?.classList.contains('navigation-open')).toBe(true);

    toggle.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await fixture.whenStable();
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(shell.querySelector('app-sidebar')?.classList.contains('navigation-open')).toBe(false);
    expect(document.activeElement).toBe(toggle);
  });
});
