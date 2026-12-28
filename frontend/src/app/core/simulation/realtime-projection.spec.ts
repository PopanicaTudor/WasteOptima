import { containerId, largeVersion, otherRunId, runId, vehicleId, wireProjection } from './realtime-fixture.spec-data';
import { parseProjection, projectionSignature } from './realtime-projection';

describe('T18 projection decoding', () => {
  it('distinguishes an absent projection from a valid run with omitted collections', () => {
    expect(parseProjection(null, runId)).toBeNull();
    const empty = { ...wireProjection('0'), containers: undefined, vehicles: undefined, active_alerts: undefined,
      live_metrics: { container_count: 0, vehicle_count: 0, active_alert_count: 0, full_container_count: 0,
        waste_volume_ml: '0', excess_generated_ml: '0', vehicle_load_ml: '0', distance_travelled_mm: '0' } };
    expect(parseProjection(empty, runId)).toMatchObject({ containers: [], vehicles: [], alerts: [], metrics: empty.live_metrics });
  });

  it('preserves bigint strings, normalizes omitted nullable fields and ignores object key order', () => {
    const wire = wireProjection();
    const parsed = parseProjection(wire, runId)!;
    expect(parsed.run.state_version).toBe(largeVersion);
    expect(parsed.run.simulated_at).toBe(wire.simulated_time);
    expect(parsed.run.ended_at).toBeNull();
    expect(parsed.containers[0]).toMatchObject({ reference_platform_id: null, routing_node: null });
    expect(parsed.vehicles[0]).toMatchObject({ capacity_ml: '9007199254740993000', last_simulated_at: null });
    const explicit = parseProjection({ ...wire, vehicles: { [vehicleId]: { last_simulated_at: null, ...wire.vehicles[vehicleId] } } }, runId)!;
    expect(projectionSignature(explicit)).toBe(projectionSignature(parsed));
  });

  it('rejects malformed or internally inconsistent projections as a whole', () => {
    const wire = wireProjection();
    for (const change of [
      { schema_version: 2 }, { run_id: otherRunId }, { status: 'unknown' }, { state_version: 9007199254740992 },
      { state_version: '9223372036854775808' }, { simulated_time: '2026-02-31T12:00:00Z' },
      { containers: { [vehicleId]: wire.containers[containerId] } },
      { containers: { [containerId]: { ...wire.containers[containerId], latitude: 91 } } },
      { vehicles: { [vehicleId]: { ...wire.vehicles[vehicleId], run_id: otherRunId } } },
      { vehicles: { [vehicleId]: { ...wire.vehicles[vehicleId], fraction_code: 'other' } } },
      { vehicles: { [vehicleId]: { ...wire.vehicles[vehicleId], load_ml: 5 } } },
      { active_alerts: undefined }, { live_metrics: { ...wire.live_metrics, waste_volume_ml: '1' } },
    ]) expect(() => parseProjection({ ...wire, ...change }, runId)).toThrow('Invalid real-time simulation projection');
  });
});
