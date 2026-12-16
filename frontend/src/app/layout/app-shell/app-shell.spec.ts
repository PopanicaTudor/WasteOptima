import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import type { User } from 'firebase/auth';
import { BehaviorSubject, filter } from 'rxjs';
import { routes } from '../../app.routes';
import { FirebaseService, FirebaseSession } from '../../core/firebase/firebase.service';
import type { Role } from '../../core/firebase/roles';
import { GIS_MAP_LOADER } from '../../shared/components/gis-map/gis-map';
import { AppShell } from './app-shell';

describe('AppShell', () => {
  const user = { uid: 'test-user', email: 'demo@example.test' } as User;
  const sessionState = signal<FirebaseSession>({ status: 'unauthenticated' });
  const session = new BehaviorSubject(sessionState());
  const login = vi.fn();
  const logout = vi.fn();
  function setSession(state: FirebaseSession): void {
    sessionState.set(state);
    session.next(state);
  }
  const authenticate = (role: Role) => setSession({ status: 'authenticated', role, user });

  beforeEach(() => {
    setSession({ status: 'unauthenticated' });
    login.mockReset().mockImplementation(() => authenticate('administrator'));
    logout.mockReset().mockImplementation(() => setSession({ status: 'unauthenticated' }));
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    TestBed.configureTestingModule({
      imports: [AppShell],
      providers: [
        provideRouter(routes),
        { provide: GIS_MAP_LOADER, useValue: vi.fn().mockResolvedValue(null) },
        { provide: FirebaseService, useValue: {
          sessionState, settledSession: session.pipe(filter((state) => state.status !== 'loading')),
          connectionState: signal('connected'), login, logout,
        } },
      ],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('renders only the analyst links and marks the active route', async () => {
    authenticate('analyst');
    const fixture = TestBed.createComponent(AppShell);
    await fixture.whenStable();
    await TestBed.inject(Router).navigateByUrl('/history');
    await fixture.whenStable();

    const shell: HTMLElement = fixture.nativeElement;
    const navigation = shell.querySelector('nav[aria-label="Navigare principală"]');
    const links = Array.from(navigation?.querySelectorAll<HTMLAnchorElement>('.nav-link') ?? []);

    expect(links.map((link) => link.textContent?.trim())).toEqual([
      'Analiză urbană', 'Simulări și rezultate', 'Istoric',
    ]);
    expect(navigation?.querySelector('[aria-current="page"]')?.getAttribute('href')).toBe('/history');
    expect(shell.querySelector('main h1')?.textContent).toBe('Istoric');
  });

  it('opens the mobile navigation and returns focus to the toggle on Escape', async () => {
    authenticate('operator');
    const fixture = TestBed.createComponent(AppShell);
    await TestBed.inject(Router).navigateByUrl('/history');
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

  it('hides navigation on login, signs in, shows the account, and signs out from the header', async () => {
    const fixture = TestBed.createComponent(AppShell);
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/login');
    await fixture.whenStable();
    const shell: HTMLElement = fixture.nativeElement;
    expect(shell.querySelector('app-header')).toBeNull();
    expect(shell.querySelector('app-sidebar')).toBeNull();
    const email = shell.querySelector<HTMLInputElement>('#login-email')!;
    const password = shell.querySelector<HTMLInputElement>('#login-password')!;
    email.value = 'demo@example.test';
    password.value = 'demo password';
    shell.querySelector<HTMLButtonElement>('.password button')!.click();
    await fixture.whenStable();
    expect(password.type).toBe('text');
    shell.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await vi.waitFor(() => expect(router.url).toBe('/administration'));

    expect(login).toHaveBeenCalledExactlyOnceWith('demo@example.test', 'demo password');
    expect(shell.querySelector('.identity')?.textContent).toContain('demo@example.test');
    expect(shell.querySelector('.identity')?.textContent).toContain('Administrator');
    expect([...shell.querySelectorAll('.nav-link')].map((link) => link.getAttribute('href'))).toEqual(['/administration']);

    shell.querySelector<HTMLButtonElement>('.logout')!.click();
    await vi.waitFor(() => expect(router.url).toBe('/login'));
    expect(logout).toHaveBeenCalledOnce();
    expect(shell.querySelector('app-header')).toBeNull();
    expect(shell.querySelector('app-sidebar')).toBeNull();
  });

  it('renders a friendly sign-in error without showing the Firebase error text', async () => {
    login.mockRejectedValueOnce({ code: 'auth/invalid-credential', message: 'raw Firebase error' });
    const fixture = TestBed.createComponent(AppShell);
    await TestBed.inject(Router).navigateByUrl('/login');
    await fixture.whenStable();
    const shell: HTMLElement = fixture.nativeElement;
    shell.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await vi.waitFor(() => expect(shell.querySelector('[role=alert]')?.textContent).toContain('incorecte'));
    expect(shell.textContent).not.toContain('raw Firebase error');
    expect(shell.querySelector('app-sidebar')).toBeNull();
  });

  it('redirects to login if a role is revoked while a protected page is open', async () => {
    authenticate('operator');
    const fixture = TestBed.createComponent(AppShell);
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/history');
    await fixture.whenStable();
    const shell: HTMLElement = fixture.nativeElement;
    expect(shell.querySelector('app-sidebar')).not.toBeNull();
    setSession({ status: 'role-missing', user });
    await vi.waitFor(() => expect(router.url).toBe('/login'));
    expect(shell.querySelector('app-sidebar')).toBeNull();
    expect(shell.textContent).toContain('nu are un rol valid');
  });
});
