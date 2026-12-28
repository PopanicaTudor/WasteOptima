import Basemap from '@arcgis/core/Basemap.js';
import ArcgisMapModel from '@arcgis/core/Map.js';
import arcgisConfig from '@arcgis/core/config.js';
import { subclass } from '@arcgis/core/core/accessorSupport/decorators.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import type Layer from '@arcgis/core/layers/Layer.js';
import WebTileLayer from '@arcgis/core/layers/WebTileLayer.js';
import { setAssetPath as setCommonAssetPath } from '@arcgis/common-components';
import { setAssetPath as setMapAssetPath } from '@arcgis/map-components';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { setAssetPath as setCalciteAssetPath } from '@esri/calcite-components';
import { MapCenter, SECTOR_6_ZOOM } from './gis-map.config';
import { createBoundaryLayer, createPlatformLayer } from './gis-map.layers';
import { operationalLayers } from './gis-map.operational-layers';
import { routeLayers } from './gis-map.route-layers';
import type { RouteFilter } from './gis-map.routes';
import type { RunMapData } from './gis-map.operations';
import type { CollectionPlatform } from './gis-map.platforms';
import type { FractionFilter, RunRoute, RunVehicle } from '../../../core/simulation/simulation.models';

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
  showRun(runId: string, data: RunMapData | null, vehicles: RunVehicle[], signal: AbortSignal): Promise<void>;
  showRoutes(routes: RunRoute[], signal: AbortSignal): Promise<void>;
  setFraction(fraction: FractionFilter): void;
  setVehiclesVisible(visible: boolean): void;
  setRouteFilter(filter: RouteFilter): void;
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

  const closePopup = () => void element.closePopup().catch(() => undefined);
  const getPopup = () => element.popup;
  const runLayers = operationalLayers(map, closePopup, getPopup);
  const collectionRoutes = routeLayers(map, closePopup, getPopup);
  const orderLayers = () => {
    collectionRoutes.raiseLines();
    runLayers.raiseLayers();
    collectionRoutes.raiseStops();
  };
  return {
    addBoundary: (url, signal) => addLayer(map, createBoundaryLayer(url), signal, 0),
    async addPlatforms(platforms, signal) {
      await addLayer(map, createPlatformLayer(platforms, operational), signal);
      orderLayers();
    },
    async showRun(runId, data, vehicles, request) {
      await runLayers.showRun(runId, data, vehicles, request);
      if (!request.aborted) orderLayers();
    },
    async showRoutes(routes, request) {
      await collectionRoutes.showRoutes(routes, request);
      if (!request.aborted) orderLayers();
    },
    setFraction: runLayers.setFraction,
    setVehiclesVisible: runLayers.setVehiclesVisible,
    setRouteFilter: collectionRoutes.setRouteFilter,
  };
}
