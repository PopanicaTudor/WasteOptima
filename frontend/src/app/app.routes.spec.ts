import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { signal } from '@angular/core';
import { BehaviorSubject, filter } from 'rxjs';
import type { User } from 'firebase/auth';
import { routes } from './app.routes';
import { FirebaseService, FirebaseSession } from './core/firebase/firebase.service';
import type { Role } from './core/firebase/roles';
import { GIS_MAP_LOADER } from './shared/components/gis-map/gis-map';

describe('application routes', () => {
  const user = { uid: 'demo-uid', email: 'demo@example.test' } as User;
  const session = new BehaviorSubject<FirebaseSession>({ status: 'unauthenticated' });
  const authenticate = (role: Role) => session.next({ status: 'authenticated', user, role });
  beforeEach(() => {
    session.next({ status: 'unauthenticated' });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        { provide: GIS_MAP_LOADER, useValue: vi.fn().mockResolvedValue(null) },
        { provide: FirebaseService, useValue: {
          settledSession: session.pipe(filter((state) => state.status !== 'loading')),
          sessionState: () => session.value,
          connectionState: signal('connected'),
        } },
      ],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('redirects an unauthenticated direct URL to the login page', async () => {
    const harness = await RouterTestingHarness.create('/administration');
    expect(TestBed.inject(Router).url).toBe('/login');
    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe('Autentificare');
  });

  it.each([
    ['operator', '/dashboard', 'Dashboard operațional'],
    ['operator', '/history', 'Istoric'],
    ['analyst', '/urban-analysis', 'Analiză urbană'],
    ['analyst', '/simulations', 'Simulări și rezultate'],
    ['analyst', '/history', 'Istoric'],
    ['administrator', '/administration', 'Administrare'],
  ] as const)('allows %s to render %s with its Romanian heading', async (role, path, heading) => {
    authenticate(role);
    const harness = await RouterTestingHarness.create(path);
    expect(TestBed.inject(Router).url).toBe(path);
    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe(heading);
  });

  it.each([
    ['operator', '/administration', '/dashboard'],
    ['analyst', '/dashboard', '/urban-analysis'],
    ['administrator', '/history', '/administration'],
    ['operator', '/', '/dashboard'],
    ['analyst', '/', '/urban-analysis'],
    ['administrator', '/', '/administration'],
    ['analyst', '/login', '/urban-analysis'],
  ] as const)('redirects %s from %s to its default page %s', async (role, requested, home) => {
    authenticate(role);
    await RouterTestingHarness.create(requested);
    expect(TestBed.inject(Router).url).toBe(home);
  });

  it.each(['role-missing', 'role-error'] as const)('denies protected access when the session is %s', async (status) => {
    session.next({ status, user });
    const harness = await RouterTestingHarness.create('/history');
    expect(TestBed.inject(Router).url).toBe('/login');
    expect(harness.routeNativeElement?.querySelector('[role=status]')?.textContent).toContain(user.email);
  });

  it('waits during Auth restoration or role loading before activating a route', async () => {
    session.next({ status: 'loading' });
    const harness = await RouterTestingHarness.create();
    const navigation = harness.navigateByUrl('/history');
    await vi.waitFor(() => expect(session.observed).toBe(true));
    expect(harness.routeNativeElement).toBeNull();
    authenticate('analyst');
    await navigation;
    expect(TestBed.inject(Router).url).toBe('/history');
  });

  it('renders the not-found page with a link to the current role home', async () => {
    authenticate('analyst');
    const harness = await RouterTestingHarness.create('/pagina-inexistenta');

    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe('Pagină negăsită');
    expect(harness.routeNativeElement?.querySelector('a')?.getAttribute('href')).toBe('/');
  });
});
