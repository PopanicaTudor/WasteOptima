import { classifyFill, fillBasisPoints, groupContainers, matchingContainers, platformFill } from './gis-map.operations';

const row = {
  run_id: 'test-run',
  run_platform_id: 'platform-one',
  reference_platform_id: null,
  platform_label: 'Platformă simulată',
  longitude: 26.02,
  latitude: 44.44,
  fraction_code: 'PLASTIC_METAL',
  volume_ml: '50000',
  capacity_ml: '100000',
  status: 'available',
  last_simulated_at: null,
};

describe('operational map data', () => {
  it('groups containers by run platform and preserves run coordinates and optional reference IDs', () => {
    const platforms = groupContainers([
      row,
      { ...row, fraction_code: 'PAPER_CARDBOARD', volume_ml: '92000' },
      { ...row, run_platform_id: 'platform-two', reference_platform_id: 17, longitude: 26.03, volume_ml: '0' },
    ], 'test-run');

    expect(platforms).toMatchObject([
      { id: 'platform-one', referenceId: null, longitude: 26.02, latitude: 44.44 },
      { id: 'platform-two', referenceId: 17, longitude: 26.03, latitude: 44.44 },
    ]);
    expect(matchingContainers(platforms[0], 'all')).toHaveLength(2);
    expect(matchingContainers(platforms[0], 'PAPER_CARDBOARD')).toHaveLength(1);
    expect(matchingContainers(platforms[0], 'RESIDUAL')).toHaveLength(0);
    expect(platformFill(platforms[0], 'all')).toBe(9200);
    expect(platformFill(platforms[0], 'PLASTIC_METAL')).toBe(5000);
    expect(platformFill(platforms[0], 'RESIDUAL')).toBeNull();
    expect(platformFill(platforms[1], 'PLASTIC_METAL')).toBe(0);
    expect(() => groupContainers([row], 'another-run')).toThrow();
    expect(groupContainers([], 'test-run')).toEqual([]);
  });

  it('distinguishes an actual zero from unavailable volume, capacity and timestamps', () => {
    const [platform] = groupContainers([
      { ...row, volume_ml: null },
      { ...row, fraction_code: 'PAPER_CARDBOARD', capacity_ml: '0' },
      { ...row, fraction_code: 'RESIDUAL', volume_ml: '0', last_simulated_at: '2026-01-01T10:00:00Z' },
    ], 'test-run');

    expect(platform.containers).toMatchObject([
      { volumeMl: null, fillBasisPoints: null, simulatedAt: null },
      { capacityMl: 0n, fillBasisPoints: null },
      { volumeMl: 0n, fillBasisPoints: 0, simulatedAt: '2026-01-01T10:00:00Z' },
    ]);
    expect(platformFill(platform, 'all')).toBe(0);
  });

  it('uses exact milliliters at the boundaries of large bigint values', () => {
    const capacity = 9_000_000_000_000_000_000n;
    expect(fillBasisPoints(capacity - 1n, capacity)).toBe(9999);
    expect(fillBasisPoints(capacity, capacity)).toBe(10_000);
    expect(fillBasisPoints(capacity * 8n / 10n - 1n, capacity)).toBe(7999);
    expect(fillBasisPoints(0n, 123n)).toBe(0);
    expect(fillBasisPoints(12n, 10n)).toBeNull();
  });

  it('classifies fill relative to thresholds above, below and at the color boundaries', () => {
    expect([null, 0, 4999, 5000, 7999, 8000, 9999, 10_000].map((fill) => classifyFill(fill, 8000)))
      .toEqual(['unavailable', 'low', 'low', 'medium', 'medium', 'threshold', 'threshold', 'full']);
    expect([2999, 3000, 4500].map((fill) => classifyFill(fill, 3000))).toEqual(['low', 'threshold', 'threshold']);
    expect(classifyFill(5000, 5000)).toBe('threshold');
    expect(classifyFill(9999, 10_000)).toBe('medium');
    expect(classifyFill(10_000, 10_000)).toBe('full');
  });
});
