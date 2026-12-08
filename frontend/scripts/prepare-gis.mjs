import { mkdir, readFile, writeFile } from 'node:fs/promises';

const source = new URL('../../data/', import.meta.url);
const target = new URL('../src/gis-local/', import.meta.url);
const resources = [
  ['raw/sector6_boundary.geojson', ['Polygon', 'MultiPolygon']],
  ['processed/collection_platforms_population.geojson', ['Point']],
  ['processed/population_cells.geojson', ['Point']],
  ['processed/sector6_roads.geojson', ['LineString', 'MultiLineString']],
];
const coordinateDepth = { Point: 0, LineString: 1, MultiLineString: 2, Polygon: 2, MultiPolygon: 3 };
const allowedCrs = new Set(['urn:ogc:def:crs:OGC:1.3:CRS84', 'OGC:CRS84', 'EPSG:4326']);

function positions(geometry) {
  const { type, coordinates } = geometry;
  const depth = coordinateDepth[type];
  if (depth === undefined || !Array.isArray(coordinates)) return [];
  return depth === 0 ? [coordinates] : coordinates.flat(depth - 1);
}

function isBucharestPosition(position) {
  if (!Array.isArray(position) || position.length < 2 || !position.every(Number.isFinite)) return false;
  const [longitude, latitude] = position;
  return longitude >= 25.8 && longitude <= 26.3 && latitude >= 44.25 && latitude <= 44.65;
}

async function prepare(relativePath, types) {
  const input = JSON.parse((await readFile(new URL(relativePath, source), 'utf8')).replace(/^\uFEFF/, ''));
  if (input?.type !== 'FeatureCollection' || !Array.isArray(input.features) ||
      (input.crs != null && !allowedCrs.has(input.crs?.properties?.name))) {
    throw new Error(`${relativePath} must be a WGS 84 GeoJSON FeatureCollection.`);
  }

  const features = [];
  const bounds = [Infinity, Infinity, -Infinity, -Infinity];
  for (const feature of input.features) {
    if (feature?.type !== 'Feature' || !feature.geometry ||
        typeof feature.properties !== 'object' || Array.isArray(feature.properties)) {
      throw new Error(`${relativePath} contains an invalid feature.`);
    }

    // The boundary export also contains a label point.
    if (relativePath.startsWith('raw/') && feature.geometry.type === 'Point') continue;
    const coordinates = positions(feature.geometry);
    if (!types.includes(feature.geometry.type) || !coordinates.length || !coordinates.every(isBucharestPosition)) {
      throw new Error(`${relativePath} contains an unexpected geometry or coordinate order.`);
    }
    for (const [longitude, latitude] of coordinates) {
      bounds[0] = Math.min(bounds[0], longitude);
      bounds[1] = Math.min(bounds[1], latitude);
      bounds[2] = Math.max(bounds[2], longitude);
      bounds[3] = Math.max(bounds[3], latitude);
    }
    // GeoJSONLayer expects scalar attributes, so leave nested source metadata out of the copy.
    const properties = Object.fromEntries(Object.entries(feature.properties ?? {}).filter(
      ([, value]) => value === null || ['string', 'number', 'boolean'].includes(typeof value),
    ));
    features.push({ ...feature, properties });
  }
  if (!features.length) throw new Error(`${relativePath} contains no usable features.`);
  return { name: relativePath.split('/').at(-1), data: { type: 'FeatureCollection', features }, bounds };
}

try {
  const prepared = await Promise.all(resources.map(([file, types]) => prepare(file, types)));
  await mkdir(target, { recursive: true });
  for (const { name, data } of prepared) {
    await writeFile(new URL(name, target), JSON.stringify(data) + '\n');
    console.log(`${name}: ${data.features.length} features`);
  }
  await writeFile(new URL('sector6-view.json', target), JSON.stringify({ bounds: prepared[0].bounds }) + '\n');
} catch (error) {
  console.error(`GIS preparation failed: ${error.message}`);
  process.exitCode = 1;
}
