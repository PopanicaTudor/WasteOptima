import type ArcgisMapModel from '@arcgis/core/Map.js';
import type Popup from '@arcgis/core/widgets/Popup.js';
import type { RunRoute } from '../../../core/simulation/simulation.models';
import { createRouteLayers, routeDefinition, RouteFilter, VEHICLE_ROUTE_COLORS } from './gis-map.routes';

type OpenPopup = Pick<Popup, 'visible' | 'features' | 'selectedFeatureIndex'>;

export function routeLayers(map: ArcgisMapModel, closePopup: () => void, getPopup?: () => OpenPopup | null | undefined) {
  let attached: ReturnType<typeof createRouteLayers> | undefined;
  let revision = 0;
  let filter: RouteFilter = { fraction: 'all', routeId: '', visible: true };
  const colors = new Map<string, string>();
  const vehicleColor = (id: string) => {
    const color = colors.get(id) ?? VEHICLE_ROUTE_COLORS[colors.size % VEHICLE_ROUTE_COLORS.length];
    colors.set(id, color);
    return color;
  };

  function prunePopup(visible: RouteFilter): void {
    const popup = getPopup?.();
    if (!popup?.visible) return;
    const selected = popup.features[popup.selectedFeatureIndex];
    const features = popup.features.filter(({ attributes }) => {
      if (attributes?.graphic_kind !== 'route' && attributes?.graphic_kind !== 'route_stop') return true;
      return visible.visible && (!visible.routeId || attributes.route_id === visible.routeId)
        && (visible.fraction === 'all' || attributes.fraction_code === visible.fraction);
    });
    if (features.length === popup.features.length) return;
    if (!features.length) closePopup();
    else {
      popup.features = features;
      popup.selectedFeatureIndex = selected ? Math.max(0, features.indexOf(selected)) : 0;
    }
  }

  function clear(): void {
    if (!attached) return;
    prunePopup({ ...filter, visible: false });
    map.removeMany([attached.lines, attached.stops]);
    attached.lines.destroy();
    attached.stops.destroy();
    attached = undefined;
  }

  function applyFilter(pair: NonNullable<typeof attached>): void {
    for (const layer of [pair.lines, pair.stops]) {
      layer.definitionExpression = routeDefinition(filter);
      layer.visible = filter.visible;
    }
  }

  return {
    async showRoutes(routes: RunRoute[], signal: AbortSignal): Promise<void> {
      signal.throwIfAborted();
      const request = ++revision;
      clear();
      if (!routes.length) return;
      for (const id of [...new Set(routes.map((route) => route.vehicle_id))].sort()) vehicleColor(id);
      const pair = createRouteLayers(routes, vehicleColor);
      const layers = [pair.lines, pair.stops];
      try {
        const results = await Promise.allSettled(layers.map((layer) => layer.load({ signal })));
        const failure = results.find((result) => result.status === 'rejected');
        if (failure) throw failure.reason;
        signal.throwIfAborted();
        if (request === revision) {
          applyFilter(pair);
          map.addMany(layers);
          attached = pair;
          return;
        }
      } catch (error) {
        for (const layer of layers) layer.destroy();
        throw error;
      }
      for (const layer of layers) layer.destroy();
    },
    setRouteFilter(next: RouteFilter): void {
      filter = next;
      if (!attached) return;
      applyFilter(attached);
      prunePopup(filter);
    },
    raiseLines(): void {
      if (attached) map.reorder(attached.lines, map.layers.length - 1);
    },
    raiseStops(): void {
      if (attached) map.reorder(attached.stops, map.layers.length - 1);
    },
  };
}
