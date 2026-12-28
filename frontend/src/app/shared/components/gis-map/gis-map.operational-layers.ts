import type Graphic from '@arcgis/core/Graphic.js';
import type ArcgisMapModel from '@arcgis/core/Map.js';
import type FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import type Popup from '@arcgis/core/widgets/Popup.js';
import type { FractionFilter, RunVehicle } from '../../../core/simulation/simulation.models';
import { createOperationalLayer, createVehicleLayer, setOperationalFraction, vehicleFractionExpression } from './gis-map.layers';
import type { RunMapData } from './gis-map.operations';

type OpenPopup = Pick<Popup, 'visible' | 'features' | 'selectedFeatureIndex'>;

function updatePopup(popup: OpenPopup, operations?: FeatureLayer, vehicles?: FeatureLayer, fraction: FractionFilter = 'all'): boolean {
  const selected = popup.selectedFeatureIndex;
  const updated = popup.features.map((feature) => {
    const kind = feature.attributes?.graphic_kind;
    if (kind !== 'operational_vehicle' && kind !== 'operational_platform') return feature;
    const key = kind === 'operational_vehicle' ? 'vehicle_id' : 'run_platform_id';
    const id = feature.attributes?.[key];
    if (!id) return feature;
    const layer = key === 'vehicle_id' ? vehicles : operations;
    const graphic = layer?.source.find((item) => item.attributes[key] === id
      && (kind === 'operational_platform' || fraction === 'all' || item.attributes.fraction_code === fraction))?.clone();
    if (graphic && layer) graphic.popupTemplate = layer.popupTemplate;
    return graphic;
  });
  const features = updated.filter((feature): feature is Graphic => feature !== undefined);
  if (!features.length) return false;
  if (updated.some((feature, index) => feature !== popup.features[index])) {
    popup.features = features;
    popup.selectedFeatureIndex = updated[selected] ? features.indexOf(updated[selected]) : 0;
  }
  return true;
}

export function operationalLayers(map: ArcgisMapModel, closePopup: () => void, getPopup?: () => OpenPopup | null | undefined) {
  let operations: { layer: FeatureLayer; data: RunMapData } | undefined;
  let vehicles: FeatureLayer | undefined;
  let vehiclesVisible = true;
  let fraction: FractionFilter = 'all';
  let currentRun = '';
  let revision = 0;
  const raiseLayers = () => {
    if (operations) map.reorder(operations.layer, map.layers.length - 1);
    if (vehicles) map.reorder(vehicles, map.layers.length - 1);
  };
  const clear = (dismissPopup = true) => {
    const layers = [operations?.layer, vehicles].filter((layer) => layer !== undefined);
    const popup = getPopup?.();
    if (dismissPopup && layers.length && popup?.visible && !updatePopup(popup)) closePopup();
    map.removeMany(layers);
    for (const layer of layers) layer.destroy();
    operations = vehicles = undefined;
  };
  return {
    raiseLayers,
    async showRun(runId: string, data: RunMapData | null, rows: RunVehicle[], signal: AbortSignal): Promise<void> {
      signal.throwIfAborted();
      const request = ++revision;
      if (runId !== currentRun || (!data && !rows.length)) clear();
      currentRun = runId;
      const nextOperations = data?.platforms.length ? createOperationalLayer(data, fraction) : undefined;
      const nextVehicles = rows.length ? createVehicleLayer(rows, fraction) : undefined;
      const layers = [nextOperations, nextVehicles].filter((layer) => layer !== undefined);
      if (!layers.length) {
        clear();
        return;
      }
      try {
        const results = await Promise.allSettled(layers.map((layer) => layer.load({ signal })));
        const failure = results.find((result) => result.status === 'rejected');
        if (failure) throw failure.reason;
        signal.throwIfAborted();
        if (request !== revision) {
          for (const layer of layers) layer.destroy();
          return;
        }
        if (nextOperations && data) setOperationalFraction(nextOperations, data, fraction);
        if (nextVehicles) {
          nextVehicles.definitionExpression = vehicleFractionExpression(fraction);
          nextVehicles.visible = vehiclesVisible;
        }
        // Keep the popup's feature list and selection current before discarding the old layers.
        const popup = getPopup?.();
        clear(popup?.visible ? !updatePopup(popup, nextOperations, nextVehicles?.visible ? nextVehicles : undefined, fraction) : false);
        map.addMany(layers);
        operations = nextOperations && data ? { layer: nextOperations, data } : undefined;
        vehicles = nextVehicles;
      } catch (error) {
        for (const layer of layers) layer.destroy();
        throw error;
      }
    },
    setFraction(next: FractionFilter) {
      if (fraction === next) return;
      fraction = next;
      if (operations) setOperationalFraction(operations.layer, operations.data, fraction);
      if (vehicles) vehicles.definitionExpression = vehicleFractionExpression(fraction);
      const popup = getPopup?.();
      if (popup?.visible && !updatePopup(popup, operations?.layer, vehicles?.visible ? vehicles : undefined, fraction)) closePopup();
    },
    setVehiclesVisible(visible: boolean) {
      if (vehiclesVisible === visible) return;
      vehiclesVisible = visible;
      if (vehicles) {
        vehicles.visible = visible;
        const popup = getPopup?.();
        if (!visible && popup?.visible && !updatePopup(popup, operations?.layer)) closePopup();
      }
    },
  };
}
