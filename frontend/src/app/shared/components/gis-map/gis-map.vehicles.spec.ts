import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FirebaseService } from '../../../core/firebase/firebase.service';
import { SimulationApi } from '../../../core/simulation/simulation-api.service';
import { RunVehicle, VEHICLE_STATUSES } from '../../../core/simulation/simulation.models';
import { createVehicleLayer, vehicleFractionExpression } from './gis-map.layers';
import { matchingVehicles, vehicleLoadBasisPoints } from './gis-map.vehicles';

const vehicle: RunVehicle = {
  run_id: 'test-run',
  vehicle_id: '00000000-0000-4000-8000-000000000022',
  logical_key: 'vehicle-22',
  fraction_code: 'PLASTIC_METAL',
  longitude: 26.0204321,
  latitude: 44.4401234,
  capacity_ml: '9007199254740993000',
  load_ml: '9007199254740992999',
  distance_travelled_mm: '987654321098765432',
  status: 'idle',
  last_simulated_at: null,
};
const getToken = async () => 'test-token';

describe('vehicle API mapping', () => {
  let api: SimulationApi;
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [{ provide: FirebaseService, useValue: {
      getIdToken: getToken, sessionState: signal({ status: 'authenticated', role: 'operator', user: { uid: 'demo' } }),
    } }] });
    api = TestBed.inject(SimulationApi);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('uses the selected run and preserves UUIDs, coordinates and bigint strings', async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({ data: [vehicle] }));
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    expect(await api.vehicles('test-run', signal)).toEqual([vehicle]);
    expect(fetch).toHaveBeenCalledWith('/api/v1/runs/test-run/vehicles', {
      signal, headers: { Authorization: 'Bearer test-token' }, redirect: 'error', mode: 'same-origin',
    });
  });

  it('accepts empty results and rejects a different run, invalid coordinates, status or numeric bigint values', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    fetch.mockResolvedValueOnce(Response.json({ data: [] }));
    expect(await api.vehicles('test-run', signal)).toEqual([]);
    for (const data of [
      [{ ...vehicle, run_id: 'another-run' }],
      [{ ...vehicle, latitude: 91 }],
      [{ ...vehicle, status: 'running' }],
      [{ ...vehicle, load_ml: 1 }],
      [vehicle, vehicle],
    ]) {
      fetch.mockResolvedValueOnce(Response.json({ data }));
      await expect(api.vehicles('test-run', signal)).rejects.toThrow('Invalid simulation response');
    }
    fetch.mockResolvedValueOnce(new Response(null, { status: 503 }));
    await expect(api.vehicles('test-run', signal)).rejects.toThrow('API unavailable');
  });
});

it('matches only selected vehicle fractions and calculates load without rounding bigint values', () => {
  const residual: RunVehicle = { ...vehicle, fraction_code: 'RESIDUAL' };
  expect(matchingVehicles([vehicle, residual], 'all')).toEqual([vehicle, residual]);
  expect(matchingVehicles([vehicle, residual], 'RESIDUAL')).toEqual([residual]);
  expect(matchingVehicles([vehicle, residual], 'BIODEGRADABLE')).toEqual([]);
  expect(vehicleLoadBasisPoints(vehicle)).toBe(9999);
  expect(vehicleLoadBasisPoints({ ...vehicle, load_ml: vehicle.capacity_ml })).toBe(10_000);
  expect(vehicleLoadBasisPoints({ ...vehicle, load_ml: '0' })).toBe(0);
  expect(vehicleLoadBasisPoints({ ...vehicle, capacity_ml: '0' })).toBeNull();
});

it('creates an independent truck feature per vehicle and renders popup fields as text', () => {
  const other: RunVehicle = {
    ...vehicle, vehicle_id: '00000000-0000-4000-8000-000000000023', logical_key: '<img src=x onerror=alert(1)>',
    fraction_code: 'RESIDUAL', capacity_ml: '10000', load_ml: '0', distance_travelled_mm: '1500001', status: 'unloading',
  };
  const layer = createVehicleLayer([vehicle, other], 'RESIDUAL');
  try {
    expect(layer.objectIdField).toBe('object_id');
    expect(layer.spatialReference.wkid).toBe(4326);
    expect(layer.source.toArray().map((feature) => feature.attributes.object_id)).toEqual([1, 2]);
    expect(layer.source.getItemAt(0)?.attributes).toMatchObject(vehicle);
    expect(layer.definitionExpression).toBe("fraction_code = 'RESIDUAL'");
    expect(vehicleFractionExpression('all')).toBe('');
    expect(layer.renderer).toMatchObject({
      type: 'unique-value', field: 'status',
      uniqueValueInfos: Object.keys(VEHICLE_STATUSES).map((value) => ({ value, symbol: { style: 'path' } })),
    });

    const feature = layer.source.getItemAt(1);
    const content = layer.popupTemplate?.content;
    if (!feature || typeof content !== 'function') throw new Error('Missing vehicle graphic or popup');
    expect(feature.geometry).toMatchObject({ longitude: vehicle.longitude, latitude: vehicle.latitude });
    const popup = content({ graphic: feature }) as HTMLElement;
    expect(popup.querySelector('img')).toBeNull();
    expect([...popup.querySelectorAll('dd')].map((element) => element.textContent)).toEqual([
      other.logical_key, other.vehicle_id, 'Rezidual', '44,440123', '26,020432', '10 L', '0 L', '0%',
      'Descarcă', '1,500001 km', 'Indisponibil',
    ]);
  } finally {
    layer.destroy();
  }
});
