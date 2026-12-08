import { TestBed } from '@angular/core/testing';
import { centerFromBoundary, loadMapCenter, SECTOR_6_FALLBACK } from './gis-map.config';
import { GisMap, GIS_MAP_LOADER } from './gis-map';

describe('GIS map configuration', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('uses the midpoint of the prepared Sector 6 polygon bounds', () => {
    const [longitude, latitude] = centerFromBoundary({ bounds: [25.966674, 44.406118, 26.073307, 44.479676] });
    expect(longitude).toBeCloseTo(26.019991, 5);
    expect(latitude).toBeCloseTo(44.442897, 5);
  });

  it('falls back when the optional data is invalid or absent', async () => {
    expect(centerFromBoundary({ bounds: [44.4, 25.9, 44.5, 26.1] })).toEqual(SECTOR_6_FALLBACK);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    expect(await loadMapCenter('http://localhost/', true, new AbortController().signal))
      .toEqual(SECTOR_6_FALLBACK);
  });

  it('uses the fallback in production without requesting local resources', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    expect(await loadMapCenter('http://localhost/', false, new AbortController().signal))
      .toEqual(SECTOR_6_FALLBACK);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('GisMap', () => {
  const initialize = vi.fn();
  beforeEach(() => {
    initialize.mockReset().mockResolvedValue(undefined);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    TestBed.configureTestingModule({
      imports: [GisMap],
      providers: [{ provide: GIS_MAP_LOADER, useValue: initialize }],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('shows loading and then presents the map, zoom controls and attribution', async () => {
    let finish!: () => void;
    initialize.mockReturnValue(new Promise<void>((resolve) => { finish = resolve; }));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    expect(content.querySelector('[role=status]')?.textContent).toContain('Se încarcă');
    expect(initialize.mock.calls[0][1]).toEqual(SECTOR_6_FALLBACK);

    finish();
    await vi.waitFor(() => expect(content.querySelector('[role=status]')).toBeNull());
    expect(content.querySelector('arcgis-map arcgis-zoom')).not.toBeNull();
    expect(content.querySelector('.map-credit a')?.getAttribute('href'))
      .toBe('https://www.openstreetmap.org/copyright');
  });

  it('presents a Romanian error and aborts initialization after an SDK failure', async () => {
    initialize.mockRejectedValue(new Error('WebGL unavailable'));
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const content: HTMLElement = fixture.nativeElement;
    await vi.waitFor(() => {
      expect(content.querySelector('[role=status]')?.textContent).toContain('Harta nu s-a putut încărca');
    });
    expect(initialize.mock.calls[0][2].aborted).toBe(true);
    expect(content.querySelector('arcgis-map')).toBeNull();
  });

  it('signals the map runtime to release its resources on destruction', async () => {
    const fixture = TestBed.createComponent(GisMap);
    await fixture.whenStable();
    const signal: AbortSignal = initialize.mock.calls[0][2];
    const cleanup = vi.fn();
    signal.addEventListener('abort', cleanup, { once: true });

    fixture.destroy();
    expect(signal.aborted).toBe(true);
    expect(cleanup).toHaveBeenCalledOnce();
  });
});
