import ArcgisMapModel from '@arcgis/core/Map.js';
import Graphic from '@arcgis/core/Graphic.js';
import FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import { runId, wireProjection } from '../../../core/simulation/realtime-fixture.spec-data';
import { parseProjection } from '../../../core/simulation/realtime-projection';
import { groupContainers } from './gis-map.operations';
import { operationalLayers } from './gis-map.operational-layers';

describe('Operational ArcGIS layer updates', () => {
  it('replaces the whole operational pair, keeping reference layers and layer preferences', async () => {
    const map = new ArcgisMapModel();
    const reference = new FeatureLayer({ title: 'reference' });
    map.add(reference);
    const closePopup = vi.fn();
    vi.spyOn(FeatureLayer.prototype, 'load').mockImplementation(function (this: FeatureLayer) {
      return Promise.resolve(this) as ReturnType<FeatureLayer['load']>;
    });
    const referenceFeature = new Graphic({ attributes: { source_platform_id: 1 } });
    const popup = { visible: false, features: [referenceFeature], selectedFeatureIndex: 0 };
    const layers = operationalLayers(map, closePopup, () => popup);
    const display = (fill: number, signal = new AbortController().signal) => {
      const state = parseProjection(wireProjection('3', fill), runId)!;
      return layers.showRun(runId, { platforms: groupContainers(state.containers, runId), threshold: 8000 }, state.vehicles, signal);
    };
    try {
      await display(8000);
      const old = map.layers.getItemAt(1);
      layers.setFraction('RESIDUAL');
      layers.setVehiclesVisible(false);
      const oldPlatform = (old as FeatureLayer).source.getItemAt(0)!;
      popup.visible = true;
      popup.features = [referenceFeature, oldPlatform];
      popup.selectedFeatureIndex = 1;
      await display(7000);
      expect(map.layers.length).toBe(3);
      expect(map.layers.getItemAt(0)).toBe(reference);
      expect(old?.destroyed).toBe(true);
      const next = map.layers.getItemAt(1) as FeatureLayer;
      expect(next.source.getItemAt(0)?.attributes.fill_RESIDUAL).toBe('medium');
      expect(next.renderer).toMatchObject({ field: 'fill_RESIDUAL' });
      expect(map.layers.getItemAt(2)).toMatchObject({ visible: false, definitionExpression: "fraction_code = 'RESIDUAL'" });
      expect(popup.selectedFeatureIndex).toBe(1);
      expect(popup.features[0]).toBe(referenceFeature);
      expect(popup.features[1]?.attributes.fill_RESIDUAL).toBe('medium');
      expect(popup.features[1]?.popupTemplate).toBe(next.popupTemplate);

      const aborted = new AbortController();
      const stale = display(9000, aborted.signal);
      aborted.abort();
      await expect(stale).rejects.toMatchObject({ name: 'AbortError' });
      expect(map.layers.getItemAt(1)).toBe(next);
      await layers.showRun('', null, [], new AbortController().signal);
      expect(map.layers.toArray()).toEqual([reference]);
    } finally {
      map.destroy();
      vi.restoreAllMocks();
    }
  });
});
