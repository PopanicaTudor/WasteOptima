import Graphic from '@arcgis/core/Graphic.js';
import ArcgisMapModel from '@arcgis/core/Map.js';
import FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import { runId, wireProjection } from '../../../core/simulation/realtime-fixture.spec-data';
import { parseProjection } from '../../../core/simulation/realtime-projection';
import { operationalLayers } from './gis-map.operational-layers';
import { groupContainers } from './gis-map.operations';
import { routeLayers } from './gis-map.route-layers';
import { createRouteLayers, routeDefinition } from './gis-map.routes';
import { sampleRoute } from './gis-map.routes.spec-data';

function renderPopup(layer: FeatureLayer, graphic: Graphic): HTMLElement {
  const content = layer.popupTemplate?.content;
  if (typeof content !== 'function') throw new Error('Expected popup content');
  return content({ graphic }) as HTMLElement;
}

function mockFeatureLoads() {
  return vi.spyOn(FeatureLayer.prototype, 'load').mockImplementation(function (this: FeatureLayer) {
    return Promise.resolve(this) as ReturnType<FeatureLayer['load']>;
  });
}

describe('Collection route graphics', () => {
  afterEach(() => vi.restoreAllMocks());

  it('uses the exact WGS84 path and persisted stop numbers, including a disposal stop', () => {
    const planned = sampleRoute(runId);
    const active = { ...sampleRoute(runId, 'route-2'), status: 'active' as const, vehicle_id: 'vehicle-2', stops: [] };
    const { lines, stops } = createRouteLayers([planned, active], (id) => id === planned.vehicle_id ? '#224488' : '#884422');
    try {
      expect(lines.spatialReference.wkid).toBe(4326);
      expect(lines.source.getItemAt(0)?.geometry).toMatchObject({ paths: [planned.geometry.coordinates] });
      expect(stops.spatialReference.wkid).toBe(4326);
      expect(stops.source.toArray().map((feature) => feature.attributes.stop_no)).toEqual([1, 3]);
      expect(stops.labelingInfo?.[0]?.labelExpressionInfo?.expression).toBe('Text($feature.stop_no)');
      expect(stops.source.getItemAt(1)?.geometry).toMatchObject({ longitude: 26.03, latitude: 44.42 });
      expect(lines.renderer).toMatchObject({ uniqueValueInfos: [
        { value: 'route-1', label: 'Vehicul 1 · Planificat', symbol: { style: 'dash' } },
        { value: 'route-2', label: 'Vehicul 1 · Activ', symbol: { style: 'solid' } },
      ] });
      const rendered = renderPopup(lines, lines.source.getItemAt(0)!);
      expect(rendered.textContent).toContain('1,235 km');
      expect(rendered.textContent).toContain('Opriri3');
      expect(rendered.textContent).toContain('UTC');
      const pickup = renderPopup(stops, stops.source.getItemAt(0)!);
      expect(pickup.textContent).toContain('<b>Platforma 1</b>');
      expect(pickup.querySelector('b')).toBeNull();
      expect(pickup.textContent).toContain('container-1');
      const disposal = renderPopup(stops, stops.source.getItemAt(1)!);
      expect(disposal.textContent).toContain('Stație de transfer');
      expect(disposal.textContent).toContain('Finalizată');
      expect(disposal.textContent).toContain('Vehicul 1');
    } finally {
      lines.destroy();
      stops.destroy();
    }
  });

  it('changes visibility and filters in place and preserves route popup identity through telemetry', async () => {
    mockFeatureLoads();
    const map = new ArcgisMapModel();
    const reference = new FeatureLayer({ title: 'reference' });
    map.add(reference);
    const closePopup = vi.fn();
    const popup = { visible: false, features: [] as Graphic[], selectedFeatureIndex: 0 };
    const routes = routeLayers(map, closePopup, () => popup);
    const operational = operationalLayers(map, closePopup, () => popup);
    const signal = new AbortController().signal;
    const state = parseProjection(wireProjection(), runId)!;
    const route = {
      ...sampleRoute(runId), vehicle_id: state.vehicles[0].vehicle_id,
      stops: [{ ...sampleRoute(runId).stops[0], run_platform_id: state.containers[0].run_platform_id }],
    };
    try {
      await routes.showRoutes([route], signal);
      const [lines, stops] = map.layers.toArray().slice(1) as FeatureLayer[];
      const lineGraphic = lines.source.getItemAt(0)!;
      const stopGraphic = stops.source.getItemAt(0)!;
      popup.visible = true;
      popup.features = [lineGraphic, stopGraphic];
      popup.selectedFeatureIndex = 1;
      for (const fill of [9000, 8000, 7000]) {
        const next = parseProjection(wireProjection('3', fill), runId)!;
        await operational.showRun(runId, { platforms: groupContainers(next.containers, runId), threshold: 8000 }, next.vehicles, signal);
        routes.raiseLines();
        operational.raiseLayers();
        routes.raiseStops();
        expect(map.layers.length).toBe(5);
        expect(map.layers.getItemAt(0)).toBe(reference);
        expect(map.layers.getItemAt(1)).toBe(lines);
        expect(map.layers.getItemAt(4)).toBe(stops);
        expect(popup.features).toEqual([lineGraphic, stopGraphic]);
        expect(popup.selectedFeatureIndex).toBe(1);
        expect(closePopup).not.toHaveBeenCalled();
      }
      routes.setRouteFilter({ visible: true, fraction: 'RESIDUAL', routeId: route.route_id });
      const where = "fraction_code = 'RESIDUAL' AND route_id = 'route-1'";
      expect(lines.definitionExpression).toBe(where);
      expect(stops.definitionExpression).toBe(where);
      expect(routeDefinition({ visible: true, fraction: 'all', routeId: "route'1" })).toBe("route_id = 'route''1'");
      routes.setRouteFilter({ visible: false, fraction: 'all', routeId: '' });
      expect(lines.visible || stops.visible).toBe(false);
      expect(closePopup).toHaveBeenCalledOnce();
      await routes.showRoutes([], signal);
      expect(map.layers.length).toBe(3);
      expect(lines.destroyed && stops.destroyed).toBe(true);
    } finally {
      map.destroy();
    }
  });

  it('discards obsolete layer loads instead of adding old or duplicate graphics', async () => {
    const load = mockFeatureLoads();
    const map = new ArcgisMapModel();
    const routes = routeLayers(map, vi.fn());
    const signal = new AbortController().signal;
    let resume!: () => void;
    load.mockImplementationOnce(function (this: FeatureLayer) {
      return new Promise<FeatureLayer>((resolve) => { resume = () => resolve(this); }) as ReturnType<FeatureLayer['load']>;
    });
    try {
      const old = routes.showRoutes([sampleRoute(runId)], signal);
      await routes.showRoutes([sampleRoute(runId, 'route-2')], signal);
      resume();
      await old;
      expect(map.layers.length).toBe(2);
      expect((map.layers.getItemAt(0) as FeatureLayer).source.getItemAt(0)?.attributes.route_id).toBe('route-2');
    } finally {
      map.destroy();
    }
  });
});
