import PopupTemplate from '@arcgis/core/PopupTemplate.js';
import {
  FRACTION_LABELS, FractionFilter, RunMapData, formatFill, formatRunTime, matchingContainers,
} from './gis-map.operations';

const unavailable = 'Indisponibil';
const coordinates = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 6 });
const meters = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 2 });
const wholeLiters = new Intl.NumberFormat('ro-RO');

function liters(value: bigint | null): string {
  if (value === null) return unavailable;
  const fraction = String(value % 1000n).padStart(3, '0').replace(/0+$/, '');
  return `${wholeLiters.format(value / 1000n)}${fraction ? ',' + fraction : ''} L`;
}

function rows(content: HTMLElement, fields: [string, string][]): void {
  const list = document.createElement('dl');
  for (const [label, value] of fields) {
    const term = document.createElement('dt');
    const description = document.createElement('dd');
    term.textContent = label;
    description.textContent = value;
    list.append(term, description);
  }
  content.append(list);
}

export function referencePopup(): PopupTemplate {
  return new PopupTemplate({
    title: 'Platformă de referință',
    outFields: ['name', 'source_platform_id', 'latitude', 'longitude', 'road_distance_m', 'routing_node'],
    content: ({ graphic }) => {
      const { name, source_platform_id, latitude, longitude, road_distance_m, routing_node } = graphic.attributes;
      const content = document.createElement('div');
      rows(content, [
        ['Denumire', name],
        ['ID de referință', String(source_platform_id)],
        ['Latitudine', coordinates.format(latitude)],
        ['Longitudine', coordinates.format(longitude)],
        ['Distanță până la rețeaua rutieră', `${meters.format(road_distance_m)} m`],
        ['Rutare', routing_node ? 'Disponibilă' : 'Indisponibilă'],
      ]);
      return content;
    },
  });
}

export function operationalPopup(data: RunMapData, fraction: FractionFilter): PopupTemplate {
  return new PopupTemplate({
    title: 'Platformă activă',
    outFields: ['object_id'],
    content: ({ graphic }) => {
      const content = document.createElement('div');
      const platform = data.platforms[graphic.attributes.object_id - 1];
      if (!platform) {
        content.textContent = unavailable;
        return content;
      }

      const label = document.createElement('strong');
      label.textContent = platform.label;
      content.append(label);
      const containers = matchingContainers(platform, fraction);
      if (!containers.length) {
        const empty = document.createElement('p');
        empty.textContent = 'Nu există un container pentru fracția selectată.';
        content.append(empty);
      }

      for (const container of containers) {
        const section = document.createElement('section');
        const heading = document.createElement('h4');
        heading.textContent = FRACTION_LABELS[container.fraction];
        section.append(heading);
        const { fillBasisPoints: fill, status } = container;
        const statusLabel = status === 'available' ? 'Disponibil' : status === 'out_of_service' ? 'Scos din funcțiune' : unavailable;
        const thresholdStatus = fill === null ? unavailable : fill >= data.threshold ? 'Atins' : 'Neatins';
        rows(section, [
          ['Volum curent', liters(container.volumeMl)],
          ['Capacitate', liters(container.capacityMl)],
          ['Grad de umplere', fill === null ? unavailable : formatFill(fill)],
          ['Stare container', statusLabel],
          ['Ultima actualizare simulată', formatRunTime(container.simulatedAt)],
          [`Prag de colectare (${formatFill(data.threshold)})`, thresholdStatus],
        ]);
        content.append(section);
      }
      return content;
    },
  });
}
