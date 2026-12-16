import Graphic from '@arcgis/core/Graphic.js';
import Point from '@arcgis/core/geometry/Point.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import GeoJSONLayer from '@arcgis/core/layers/GeoJSONLayer.js';
import type { CollectionPlatform } from './gis-map.platforms';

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

export function createPlatformLayer(platforms: CollectionPlatform[]): FeatureLayer {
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
    popupEnabled: false,
    renderer: {
      type: 'simple',
      symbol: {
        type: 'simple-marker',
        style: 'circle',
        color: '#126b5c',
        size: 7,
        outline: { color: '#ffffff', width: 1 },
      },
    },
  });
}
