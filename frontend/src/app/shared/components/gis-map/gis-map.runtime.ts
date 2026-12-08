import Basemap from '@arcgis/core/Basemap.js';
import ArcgisMapModel from '@arcgis/core/Map.js';
import arcgisConfig from '@arcgis/core/config.js';
import { subclass } from '@arcgis/core/core/accessorSupport/decorators.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import WebTileLayer from '@arcgis/core/layers/WebTileLayer.js';
import { setAssetPath as setCommonAssetPath } from '@arcgis/common-components';
import { setAssetPath as setMapAssetPath } from '@arcgis/map-components';
import type { ArcgisMap } from '@arcgis/map-components/components/arcgis-map';
import { setAssetPath as setCalciteAssetPath } from '@esri/calcite-components';
import { MapCenter, SECTOR_6_ZOOM } from './gis-map.config';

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
    arcgisConfig.assetsPath = new URL('core/', base).href;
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

export async function initializeMap(element: ArcgisMap, center: MapCenter, signal: AbortSignal): Promise<void> {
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
  element.map = new ArcgisMapModel({ basemap: new Basemap({ baseLayers: [layer] }) });

  let cancel: () => void = () => {};
  const aborted = new Promise<never>((_, reject) => { cancel = () => reject(signal.reason); });
  signal.addEventListener('abort', cancel, { once: true });
  try {
    await Promise.race([Promise.all([layer.load({ signal }), element.viewOnReady(), firstTile]), aborted]);
  } finally {
    signal.removeEventListener('abort', cancel);
  }
}
