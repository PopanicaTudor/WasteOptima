import Graphic from '@arcgis/core/Graphic.js';
import Point from '@arcgis/core/geometry/Point.js';
import Polyline from '@arcgis/core/geometry/Polyline.js';
import SpatialReference from '@arcgis/core/geometry/SpatialReference.js';
import FeatureLayer from '@arcgis/core/layers/FeatureLayer.js';
import UniqueValueRenderer from '@arcgis/core/renderers/UniqueValueRenderer.js';
import PopupTemplate from '@arcgis/core/PopupTemplate.js';
import SimpleLineSymbol from '@arcgis/core/symbols/SimpleLineSymbol.js';
import SimpleMarkerSymbol from '@arcgis/core/symbols/SimpleMarkerSymbol.js';
import { formatRunTime } from '../../../core/simulation/simulation-display';
import {
  FRACTION_LABELS, FractionFilter, hasStopLocation, ROUTE_STATUS_LABELS, ROUTE_STOP_STATUS_LABELS, RouteStop, RunRoute,
} from '../../../core/simulation/simulation.models';
import { popupRows } from './gis-map.popups';

const STATUS_SYMBOLS = {
  planned: { style: 'dash', width: 3 },
  active: { style: 'solid', width: 4 },
  completed: { style: 'dot', width: 3 },
  cancelled: { style: 'long-dash-dot', width: 2 },
  superseded: { style: 'dash-dot', width: 2 },
  failed: { style: 'short-dash-dot-dot', width: 3 },
} as const;

export const VEHICLE_ROUTE_COLORS = [
  '#1d5ca6', '#9c3d14', '#7541a5', '#006f66', '#a32855', '#49661c', '#755418', '#265e78', '#326438',
] as const;

export interface RouteFilter {
  fraction: FractionFilter;
  routeId: string;
  visible: boolean;
}

export function routeDefinition({ fraction, routeId }: RouteFilter): string {
  const clauses = [];
  if (fraction !== 'all') clauses.push(`fraction_code = '${fraction}'`);
  if (routeId) clauses.push(`route_id = '${routeId.replaceAll("'", "''")}'`);
  return clauses.join(' AND ');
}

const kilometers = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 3 });
const unavailable = 'Indisponibil';
const baseFields = [
  { name: 'object_id', type: 'oid' }, { name: 'graphic_kind', type: 'string' }, { name: 'route_id', type: 'string' },
  { name: 'fraction_code', type: 'string' }, { name: 'vehicle_id', type: 'string' },
] as const;

function routePopup(routes: Map<string, RunRoute>): PopupTemplate {
  return new PopupTemplate({
    title: 'Traseu de colectare', outFields: ['*'],
    content: ({ graphic }) => {
      const content = document.createElement('div');
      const route = routes.get(graphic.attributes.route_id);
      if (!route) return content;
      popupRows(content, [
        ['Vehicul', route.vehicle_logical_key || route.vehicle_id], ['ID vehicul', route.vehicle_id],
        ['Fracție', FRACTION_LABELS[route.fraction_code]], ['Stare', ROUTE_STATUS_LABELS[route.status]],
        ['Distanță rutieră planificată', `${kilometers.format(route.planned_distance_m / 1000)} km`],
        ['Opriri', String(route.stops.length)], ['Creat la', formatRunTime(route.created_sim_at)],
        ['Activat la', formatRunTime(route.activated_sim_at)], ['Închis la', formatRunTime(route.closed_sim_at)],
      ]);
      return content;
    },
  });
}

function stopPopup(routes: Map<string, RunRoute>, stops: Map<number, RouteStop>): PopupTemplate {
  return new PopupTemplate({
    title: 'Oprirea {stop_no}', outFields: ['*'],
    content: ({ graphic }) => {
      const content = document.createElement('div');
      const route = routes.get(graphic.attributes.route_id);
      const stop = stops.get(graphic.attributes.object_id);
      if (!route || !stop) return content;
      const location: [string, string][] = stop.disposal_point_id
        ? [['Punct de descărcare', stop.disposal_point_name || stop.disposal_point_id]]
        : [
          ['Platformă', stop.platform_label?.trim() || stop.platform_logical_key || stop.run_platform_id || unavailable],
          ['ID platformă de referință', stop.reference_platform_id?.toString() ?? unavailable],
          ['ID container', stop.container_id ?? unavailable],
        ];
      popupRows(content, [
        ...location, ['Vehicul', route.vehicle_logical_key || route.vehicle_id], ['ID vehicul', route.vehicle_id],
        ['Fracție', FRACTION_LABELS[stop.fraction_code]], ['Stare', ROUTE_STOP_STATUS_LABELS[stop.status]],
        ['Moment simulat planificat', formatRunTime(stop.planned_sim_at)],
      ]);
      return content;
    },
  });
}

export function createRouteLayers(routes: RunRoute[], vehicleColor: (id: string) => string) {
  const routeIndex = new Map(routes.map((route) => [route.route_id, route]));
  const stopIndex = new Map<number, RouteStop>();
  const stopGraphics: Graphic[] = [];
  const stopSymbols = [];
  const lineGraphics = routes.map((route, index) => {
    for (const stop of route.stops) {
      if (!hasStopLocation(stop)) continue;
      const objectId = stopGraphics.length + 1;
      const stopType = stop.disposal_point_id ? 'disposal' : 'collection';
      stopIndex.set(objectId, stop);
      stopGraphics.push(new Graphic({
        geometry: new Point({ longitude: stop.longitude, latitude: stop.latitude, spatialReference: SpatialReference.WGS84 }),
        attributes: { graphic_kind: 'route_stop', object_id: objectId, route_id: route.route_id, stop_no: stop.stop_no,
          fraction_code: stop.fraction_code, vehicle_id: route.vehicle_id, run_platform_id: stop.run_platform_id,
          stop_symbol: `${route.route_id}:${stopType}` },
      }));
    }
    return new Graphic({
      geometry: new Polyline({ paths: [route.geometry.coordinates], spatialReference: SpatialReference.WGS84 }),
      attributes: { graphic_kind: 'route', object_id: index + 1, route_id: route.route_id, vehicle_id: route.vehicle_id,
        fraction_code: route.fraction_code, status: route.status },
    });
  });
  for (const route of routes) {
    for (const [type, style] of [['collection', 'circle'], ['disposal', 'diamond']] as const) {
      stopSymbols.push({ value: `${route.route_id}:${type}`, symbol: new SimpleMarkerSymbol({
        style, color: vehicleColor(route.vehicle_id), size: style === 'diamond' ? 23 : 19, outline: { color: '#ffffff', width: 1.25 },
      }) });
    }
  }
  const lines = new FeatureLayer({
    title: 'Trasee de colectare', source: lineGraphics, objectIdField: 'object_id', geometryType: 'polyline',
    spatialReference: SpatialReference.WGS84, fields: [...baseFields, { name: 'status', type: 'string' }],
    renderer: new UniqueValueRenderer({ field: 'route_id', uniqueValueInfos: routes.map((route) => ({
      value: route.route_id, label: `${route.vehicle_logical_key || route.vehicle_id} · ${ROUTE_STATUS_LABELS[route.status]}`,
      symbol: new SimpleLineSymbol({ ...STATUS_SYMBOLS[route.status], color: vehicleColor(route.vehicle_id) }),
    })) }),
    popupTemplate: routePopup(routeIndex),
  });
  const stops = new FeatureLayer({
    title: 'Opriri de colectare și descărcare', source: stopGraphics, objectIdField: 'object_id', geometryType: 'point',
    spatialReference: SpatialReference.WGS84, fields: [...baseFields, { name: 'stop_no', type: 'integer' },
      { name: 'run_platform_id', type: 'string' }, { name: 'stop_symbol', type: 'string' }],
    renderer: new UniqueValueRenderer({ field: 'stop_symbol', uniqueValueInfos: stopSymbols }),
    labelingInfo: [{ labelPlacement: 'center-center', labelExpressionInfo: { expression: 'Text($feature.stop_no)' },
      symbol: { type: 'text', color: '#ffffff', haloColor: '#182b30', haloSize: 1, font: { size: 9, weight: 'bold' } } }],
    popupTemplate: stopPopup(routeIndex, stopIndex),
  });
  return { lines, stops };
}
