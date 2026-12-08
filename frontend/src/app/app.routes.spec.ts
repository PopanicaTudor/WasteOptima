import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { routes } from './app.routes';

describe('application routes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideRouter(routes)] });
  });

  it('redirects the root path to the dashboard', async () => {
    const harness = await RouterTestingHarness.create('/');

    expect(TestBed.inject(Router).url).toBe('/dashboard');
    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe('Dashboard operațional');
  });

  it.each([
    ['/dashboard', 'Dashboard operațional'],
    ['/urban-analysis', 'Analiză urbană'],
    ['/simulations', 'Simulări și rezultate'],
    ['/history', 'Istoric'],
    ['/administration', 'Administrare'],
  ])('renders %s with its Romanian heading', async (path, heading) => {
    const harness = await RouterTestingHarness.create(path);

    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe(heading);
  });

  it('renders a not-found page with a dashboard link for an unknown URL', async () => {
    const harness = await RouterTestingHarness.create('/pagina-inexistenta');

    expect(harness.routeNativeElement?.querySelector('h1')?.textContent).toBe('Pagină negăsită');
    expect(harness.routeNativeElement?.querySelector('a')?.getAttribute('href')).toBe('/dashboard');
  });
});
