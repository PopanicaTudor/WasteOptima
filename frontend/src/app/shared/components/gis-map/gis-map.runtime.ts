import Basemap from '@arcgis/core/Basemap.js';
import ArcgisMapModel from '@arcgis/core/Map.js';
import arcgisConfig from '@arcgis/core/config.js';
import { subclass } from '@arcgis/core/core/accessorSupport/decorators.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import type FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import type Layer from '@arcgis/core/layers/Layer.js';
import WebTileLayer from '@arcgis/core/layers/WebTileLayer.js';
import { setAssetPath as setCommonAssetPath } from '@arcgis/common-components';
import { setAssetPath as setMapAssetPath } from '@arcgis/map-components';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { setAssetPath as setCalciteAssetPath } from '@esri/calcite-components';
import { MapCenter, SECTOR_6_ZOOM } from './gis-map.config';
import {
  createBoundaryLayer, createOperationalLayer, createPlatformLayer, createVehicleLayer,
  setOperationalFraction, vehicleFractionExpression,
} from './gis-map.layers';
import type { RunMapData } from './gis-map.operations';
import type { CollectionPlatform } from './gis-map.platforms';
import type { FractionFilter, RunVehicle } from '../../../core/simulation/simulation.models';

const TILE_URL = 'https://tile.openstreetmap.org/{level}/{col}/{row}.png';
let sdkReady: Promise<unknown> | undefined;

@subclass('wasteoptima.OpenStreetMapTiles')
class OpenStreetMapTiles extends WebTileLayer {
  onFirstTile?: () => void;

  override async fetchTile(...args: Parameters<WebTileLayer['fetchTile']>): Promise<HTMLImageElement> {
    const image = await super.fetchTile(...args);
    this.onFirstTile?.();
    this.onFirstTile = undefined;
    return image;
  }
}

function stylesheet(document: Document, url: URL): Promise<void> {
  return new Promise((resolve, reject) => {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = url.href;
    link.onload = () => resolve();
    link.onerror = () => reject(new Error('ArcGIS styles failed to load'));
    document.head.append(link);
  });
}

function configureSdk(document: Document): Promise<unknown> {
  if (!sdkReady) {
    const base = new URL('assets/arcgis/', document.baseURI);
    // ArcGIS workers append their own slash when resolving worker chunks.
    arcgisConfig.assetsPath = new URL('core', base).href;
    setCommonAssetPath(new URL('common/', base));
    setMapAssetPath(new URL('map/', base));
    setCalciteAssetPath(new URL('calcite/', base));
    sdkReady = Promise.all([
      stylesheet(document, new URL('core/esri/themes/light/main.css', base)),
      stylesheet(document, new URL('calcite/main.css', base)),
      import('@arcgis/map-components/components/arcgis-map'),
      import('@arcgis/map-components/components/arcgis-zoom'),
    ]);
  }
  return sdkReady;
}

export interface MapLayers {
  addBoundary(url: string, signal: AbortSignal): Promise<void>;
  addPlatforms(platforms: CollectionPlatform[], signal: AbortSignal): Promise<void>;
  showOperations(data: RunMapData | null, signal: AbortSignal): Promise<void>;
  showVehicles(data: RunVehicle[], signal: AbortSignal): Promise<void>;
  setFraction(fraction: FractionFilter): void;
  setVehiclesVisible(visible: boolean): void;
}

async function addLayer(map: ArcgisMapModel, layer: Layer, signal: AbortSignal, index?: number): Promise<void> {
  try {
    await layer.load({ signal });
    signal.throwIfAborted();
    map.add(layer, index);
  } catch (error) {
    layer.destroy();
    throw error;
  }
}

export async function initializeMap(
  element: ArcgisMap, center: MapCenter, signal: AbortSignal, operational = false,
): Promise<MapLayers> {
  await configureSdk(element.ownerDocument);
  signal.throwIfAborted();

  element.autoDestroyDisabled = true;
  signal.addEventListener('abort', () => void element.destroy().catch(() => undefined), { once: true });

  const layer = new OpenStreetMapTiles({
    urlTemplate: TILE_URL,
    title: 'OpenStreetMap',
  });
  const firstTile = new Promise<void>((resolve) => { layer.onFirstTile = resolve; });
  element.spatialReference = SpatialReference.WebMercator;
  element.center = center;
  element.zoom = SECTOR_6_ZOOM;
  const map = new ArcgisMapModel({ basemap: new Basemap({ baseLayers: [layer] }) });
  element.map = map;

  let cancel: () => void = () => {};
  const aborted = new Promise<never>((_, reject) => { cancel = () => reject(signal.reason); });
  signal.addEventListener('abort', cancel, { once: true });
  try {
    await Promise.race([Promise.all([layer.load({ signal }), element.viewOnReady(), firstTile]), aborted]);
  } finally {
    signal.removeEventListener('abort', cancel);
  }

  let operations: { layer: FeatureLayer; data: RunMapData } | undefined;
  let vehicles: FeatureLayer | undefined;
  let vehiclesVisible = true;
  let fraction: FractionFilter = 'all';
  const placeVehiclesOnTop = () => {
    if (vehicles) map.reorder(vehicles, map.layers.length - 1);
  };
  return {
    addBoundary: (url, signal) => addLayer(map, createBoundaryLayer(url), signal, 0),
    async addPlatforms(platforms, signal) {
      await addLayer(map, createPlatformLayer(platforms, operational), signal);
      if (operations) map.reorder(operations.layer, map.layers.length - 1);
      placeVehiclesOnTop();
    },
    async showOperations(data, signal) {
      if (operations) {
        void element.closePopup().catch(() => undefined);
        map.remove(operations.layer);
        operations.layer.destroy();
        operations = undefined;
      }
      if (!data?.platforms.length) return;

      const initialFraction = fraction;
      const layer = createOperationalLayer(data, initialFraction);
      await addLayer(map, layer, signal);
      if (signal.aborted) {
        map.remove(layer);
        layer.destroy();
        return;
      }
      if (fraction !== initialFraction) setOperationalFraction(layer, data, fraction);
      operations = { layer, data };
      placeVehiclesOnTop();
    },
    async showVehicles(data, signal) {
      if (vehicles) {
        void element.closePopup().catch(() => undefined);
        map.remove(vehicles);
        vehicles.destroy();
        vehicles = undefined;
      }
      if (!data.length) return;

      const layer = createVehicleLayer(data, fraction);
      layer.visible = vehiclesVisible;
      await addLayer(map, layer, signal);
      if (signal.aborted) {
        map.remove(layer);
        layer.destroy();
        return;
      }
      layer.definitionExpression = vehicleFractionExpression(fraction);
      layer.visible = vehiclesVisible;
      vehicles = layer;
      placeVehiclesOnTop();
    },
    setFraction(next) {
      if (fraction === next) return;
      fraction = next;
      if (operations || vehicles) void element.closePopup().catch(() => undefined);
      if (operations) setOperationalFraction(operations.layer, operations.data, fraction);
      if (vehicles) vehicles.definitionExpression = vehicleFractionExpression(fraction);
    },
    setVehiclesVisible(visible) {
      if (vehiclesVisible === visible) return;
      vehiclesVisible = visible;
      if (vehicles) {
        vehicles.visible = visible;
        if (!visible) void element.closePopup().catch(() => undefined);
      }
    },
  };
}
