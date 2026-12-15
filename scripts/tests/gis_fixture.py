"""Small independent projected-grid and directed-graph fixture, with no municipal data."""

import json
from pathlib import Path

import networkx as nx
import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from scripts.gis_manifest import INVENTORY
from scripts.validate_gis_dataset import generate_candidate


def file_path(root, role):
    return root / INVENTORY[role][0]


def save_json(root, role, payload):
    file_path(root, role).write_text(json.dumps(payload), encoding="utf-8")


def feature(kind, coords, **props):
    return {"type": "Feature", "geometry": {"type": kind, "coordinates": coords}, "properties": props}


def collection(*features):
    return {"type": "FeatureCollection", "features": list(features)}


def _raster(path, data, transform, nodata):
    with rasterio.open(path, "w", driver="GTiff", width=data.shape[1], height=data.shape[0],
                       count=1, dtype=data.dtype, crs="EPSG:32635", transform=transform, nodata=nodata) as dataset:
        dataset.write(data, 1)


def make_dataset(root: Path):
    for locator, *_ in INVENTORY.values():
        (root / locator).parent.mkdir(parents=True, exist_ok=True)
    to_wgs = Transformer.from_crs("EPSG:32635", "OGC:CRS84", always_xy=True)
    x, y = Transformer.from_crs("OGC:CRS84", "EPSG:32635", always_xy=True).transform(26.0, 44.44)
    affine = from_origin(round(x), round(y), 100, 100)
    clip = np.array([[2.5, 2.5, -9999], [0, -9999, -9999], [-9999, -9999, -9999]], dtype=np.float32)
    source = np.full((4, 4), -200, dtype=np.float64)
    source[1, 1:3] = [2.5, 2.5]
    source[2, 1] = 0
    source[2, 3] = 9  # A source pixel inside the crop extent but outside the polygon.
    _raster(file_path(root, "population_source"), source, affine, -200)
    _raster(file_path(root, "population_clip"), clip, affine @ rasterio.Affine.translation(1, 1), -9999)
    positions = [to_wgs.transform(*(affine @ (column + 0.5, 1.5))) for column in (1, 2)]
    pixel_outline = [(1.1, 1.1), (3.8, 1.1), (3.8, 2.1), (2.8, 2.1), (2.8, 3.8), (1.1, 3.8), (1.1, 1.1)]
    outline = [to_wgs.transform(*(affine @ pixel)) for pixel in pixel_outline]
    save_json(root, "boundary", collection(feature("Polygon", [outline])))
    base, enriched, cells = [], [], []
    graph = nx.MultiDiGraph(crs="EPSG:4326")
    for identifier, (lon, lat) in enumerate(positions, 1):
        node = 9_000_000_000 + identifier
        graph.add_node(node, x=lon, y=lat)
        props = {"platform_id": identifier, "name": f"Synthetic {identifier}", "longitude": lon, "latitude": lat,
                 "nearest_node": node, "routing_node": node, "nearest_node_in_scc": True,
                 "road_distance_m": 0, "routable_road_distance_m": 0, "routing_node_distance_m": 0}
        base.append(feature("Point", (lon, lat), **props))
        enriched.append(feature("Point", (lon, lat), assigned_population_cells=1, estimated_served_population=2.5, **props))
        cells.append(feature("Point", (lon, lat), platform_id=identifier, population=2.5, distance_to_platform_m=0))
    roads = []
    for u, v in ((0, 1), (1, 0)):
        node_u, node_v = 9_000_000_001 + u, 9_000_000_001 + v
        weights = {"length": 100, "travel_time": 10, "speed_kph": 36, "oneway": True}
        graph.add_edge(node_u, node_v, key=0, **weights)
        roads.append(feature("LineString", [positions[u], positions[v]], u=node_u, v=node_v, key=0, **weights))
    save_json(root, "platforms", collection(*base))
    save_json(root, "platforms_enriched", collection(*enriched))
    save_json(root, "population_cells", collection(*cells))
    save_json(root, "roads", collection(*roads))
    for role in ("graph_full", "graph_routable"):
        nx.write_graphml(graph, file_path(root, role))
    return root


@pytest.fixture
def dataset(tmp_path):
    return make_dataset(tmp_path)


@pytest.fixture
def approved(dataset):
    return generate_candidate(dataset, "synthetic-t09", provenance={"purpose": "synthetic test fixture"}).manifest
