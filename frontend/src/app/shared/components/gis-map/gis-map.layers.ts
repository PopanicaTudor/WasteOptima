import Graphic from '@arcgis/core/Graphic.js';
import Point from '@arcgis/core/geometry/Point.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import GeoJSONLayer from '@arcgis/core/layers/GeoJSONLayer.js';
import UniqueValueRenderer from '@arcgis/core/renderers/UniqueValueRenderer.js';
import SimpleMarkerSymbol from '@arcgis/core/symbols/SimpleMarkerSymbol.js';
import {
  FILL_COLORS, RunMapData, classifyFill, platformFill,
} from './gis-map.operations';
import type { CollectionPlatform } from './gis-map.platforms';
import { operationalPopup, referencePopup, vehiclePopup } from './gis-map.popups';
import { FRACTION_OPTIONS, FractionFilter, RunVehicle, VEHICLE_STATUSES } from '../../../core/simulation/simulation.models';

export function createBoundaryLayer(url: string): GeoJSONLayer {
  return new GeoJSONLayer({
    url,
    title: 'Limita administrativă a Sectorului 6',
    geometryType: 'polygon',
    popupEnabled: false,
    renderer: {
      type: 'simple',
      symbol: {
        type: 'simple-fill',
        color: [35, 70, 133, 0.08],
        outline: { color: '#234685', width: 2 },
      },
    },
  });
}

export function createPlatformLayer(platforms: CollectionPlatform[], operational = false): FeatureLayer {
  const source = platforms.map((platform) => new Graphic({
    geometry: new Point({
      longitude: platform.longitude,
      latitude: platform.latitude,
      spatialReference: SpatialReference.WGS84,
    }),
    // ArcGIS stores this flag as a numeric attribute for later filtering.
    attributes: { ...platform, nearest_node_in_scc: Number(platform.nearest_node_in_scc) },
  }));
  return new FeatureLayer({
    title: 'Platforme de colectare (referință)',
    source,
    objectIdField: 'source_platform_id',
    geometryType: 'point',
    spatialReference: SpatialReference.WGS84,
    fields: [
      { name: 'source_platform_id', type: 'oid' },
      { name: 'gis_dataset_id', type: 'string' },
      { name: 'version_label', type: 'string' },
      { name: 'name', type: 'string' },
      { name: 'longitude', type: 'double' },
      { name: 'latitude', type: 'double' },
      { name: 'nearest_node', type: 'string' },
      { name: 'routing_node', type: 'string' },
      { name: 'nearest_node_in_scc', type: 'small-integer' },
      { name: 'road_distance_m', type: 'double' },
      { name: 'routable_road_distance_m', type: 'double' },
      { name: 'routing_node_distance_m', type: 'double' },
    ],
    popupTemplate: referencePopup(),
    renderer: {
      type: 'simple',
      symbol: {
        type: 'simple-marker',
        style: 'circle',
        color: operational ? FILL_COLORS.unavailable : '#126b5c',
        size: 7,
        outline: { color: '#ffffff', width: 1 },
      },
    },
  });
}

function operationalSymbol(color: string): SimpleMarkerSymbol {
  return new SimpleMarkerSymbol({ color, size: 12, outline: { color: '#253139', width: 1.25 } });
}

export function setOperationalFraction(layer: FeatureLayer, data: RunMapData, fraction: FractionFilter): void {
  layer.renderer = new UniqueValueRenderer({
    field: `fill_${fraction}`,
    defaultSymbol: operationalSymbol(FILL_COLORS.unavailable),
    uniqueValueInfos: Object.entries(FILL_COLORS).map(([value, color]) => ({ value, symbol: operationalSymbol(color) })),
  });
  layer.popupTemplate = operationalPopup(data, fraction);
}

export function createOperationalLayer(data: RunMapData, fraction: FractionFilter): FeatureLayer {
  const source = data.platforms.map((platform, index) => new Graphic({
    geometry: new Point({
      longitude: platform.longitude, latitude: platform.latitude, spatialReference: SpatialReference.WGS84,
    }),
    attributes: {
      object_id: index + 1,
      graphic_kind: 'operational_platform',
      run_platform_id: platform.id,
      reference_platform_id: platform.referenceId,
      platform_label: platform.label,
      ...Object.fromEntries(FRACTION_OPTIONS.map((option) => [
        `fill_${option}`, classifyFill(platformFill(platform, option), data.threshold),
      ])),
    },
  }));
  const layer = new FeatureLayer({
    title: 'Platforme active în simulare',
    source,
    objectIdField: 'object_id',
    geometryType: 'point',
    spatialReference: SpatialReference.WGS84,
    fields: [
      { name: 'object_id', type: 'oid' },
      { name: 'graphic_kind', type: 'string' },
      { name: 'run_platform_id', type: 'string' },
      { name: 'reference_platform_id', type: 'integer' },
      { name: 'platform_label', type: 'string' },
      ...FRACTION_OPTIONS.map((option) => ({ name: `fill_${option}`, type: 'string' as const })),
    ],
  });
  setOperationalFraction(layer, data, fraction);
  return layer;
}

const TRUCK_PATH = 'M2 5H14V8H18L22 12V17H20L18.6 20H15.4L14 17H9L7.6 20H4.4L3 17H2Z M15 10V13H20L17 10Z';

export function vehicleFractionExpression(fraction: FractionFilter): string {
  return fraction === 'all' ? '' : `fraction_code = '${fraction}'`;
}

export function createVehicleLayer(vehicles: RunVehicle[], fraction: FractionFilter): FeatureLayer {
  const source = vehicles.map((vehicle, index) => new Graphic({
    geometry: new Point({
      longitude: vehicle.longitude, latitude: vehicle.latitude, spatialReference: SpatialReference.WGS84,
    }),
    attributes: { ...vehicle, object_id: index + 1, graphic_kind: 'operational_vehicle' },
  }));
  return new FeatureLayer({
    title: 'Vehicule de colectare',
    source,
    objectIdField: 'object_id',
    geometryType: 'point',
    spatialReference: SpatialReference.WGS84,
    definitionExpression: vehicleFractionExpression(fraction),
    fields: [
      { name: 'object_id', type: 'oid' },
      { name: 'graphic_kind', type: 'string' },
      { name: 'run_id', type: 'string' },
      { name: 'vehicle_id', type: 'string' },
      { name: 'logical_key', type: 'string' },
      { name: 'fraction_code', type: 'string' },
      { name: 'longitude', type: 'double' },
      { name: 'latitude', type: 'double' },
      { name: 'capacity_ml', type: 'string' },
      { name: 'load_ml', type: 'string' },
      { name: 'distance_travelled_mm', type: 'string' },
      { name: 'status', type: 'string' },
      { name: 'last_simulated_at', type: 'string' },
    ],
    renderer: {
      type: 'unique-value',
      field: 'status',
      uniqueValueInfos: Object.entries(VEHICLE_STATUSES).map(([value, { label, color }]) => ({
        value, label,
        symbol: new SimpleMarkerSymbol({
          style: 'path', path: TRUCK_PATH, size: 23, color, outline: { color: '#ffffff', width: 1.25 },
        }),
      })),
    },
    popupTemplate: vehiclePopup(),
  });
}
