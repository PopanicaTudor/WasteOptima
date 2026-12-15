"""Validate the existing GIS vector and graph exports without rebuilding them."""

from decimal import Decimal
from io import BytesIO
from math import isclose, isfinite
from xml.etree import ElementTree

import networkx as nx
import numpy as np
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree
from shapely import STRtree, from_wkt, get_coordinates, points, transform
from shapely.geometry import LineString, shape
from shapely.ops import unary_union

from .gis_grid import BIGINT_MAX
from .gis_manifest import parse_json, require


WGS84 = {"urn:ogc:def:crs:OGC:1.3:CRS84", "OGC:CRS84", "EPSG:4326"}
METRIC = Transformer.from_crs("OGC:CRS84", "EPSG:32635", always_xy=True)
# Match the project browser GIS context. Source geometries may extend beyond the boundary.
MIN_LON, MIN_LAT, MAX_LON, MAX_LAT = 25.8, 44.25, 26.3, 44.65
ROAD_COORD_TOLERANCE = 1e-8  # Degrees, about a millimetre in Sector 6.
METRIC_TOLERANCE = 1e-6  # Metres, allowing reprojection and export roundoff only.


def integer(value, label, low=1, high=BIGINT_MAX):
    require(type(value) is int and low <= value <= high, f"Invalid integer: {label}")
    return value


def number(value, label, *, nonnegative=False):
    require(type(value) in (int, float, Decimal) and isfinite(value)
            and (not nonnegative or value >= 0), f"Invalid finite number: {label}")
    result = float(value)
    return result if result else 0.0


def coordinates(lon, lat):
    pair = number(lon, "longitude"), number(lat, "latitude")
    require(MIN_LON <= pair[0] <= MAX_LON and MIN_LAT <= pair[1] <= MAX_LAT,
            "Unexpected coordinate order or location outside the Sector 6 context.")
    return pair


def features(raw, allowed, role):
    document = parse_json(raw, parse_float=Decimal)
    require(isinstance(document, dict) and document.get("type") == "FeatureCollection"
            and isinstance(document.get("features"), list) and document["features"],
            f"Expected nonempty GeoJSON FeatureCollection: {role}")
    if "crs" in document:
        crs = document["crs"]
        require(isinstance(crs, dict) and crs.get("type") == "name"
                and isinstance(crs.get("properties"), dict) and crs["properties"].get("name") in WGS84,
                f"Expected WGS84 longitude/latitude: {role}")
    for feature in document["features"]:
        require(isinstance(feature, dict) and feature.get("type") == "Feature"
                and isinstance(feature.get("geometry"), dict) and isinstance(feature.get("properties"), dict),
                f"Invalid GeoJSON feature: {role}")
        geom = feature["geometry"]
        kind = geom.get("type")
        require(isinstance(kind, str) and kind in allowed, f"Unsupported geometry type: {role}")
        depth = {"Point": 0, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}[kind]

        def validate_positions(value, level):
            require(isinstance(value, list) and bool(value), f"Invalid coordinate array: {role}")
            if level == 0:
                require(len(value) == 2, f"Expected 2D coordinates: {role}")
                coordinates(*value)
            else:
                if level == 1 and kind in ("Polygon", "MultiPolygon"):
                    require(len(value) >= 4 and value[0] == value[-1], f"Unclosed polygon ring: {role}")
                for part in value:
                    validate_positions(part, level - 1)

        validate_positions(geom.get("coordinates"), depth)
        geometry = shape(geom)
        require(not geometry.is_empty and geometry.is_valid, f"Invalid geometry: {role}")
        yield geometry, feature["properties"]


def boundary_polygon(raw):
    geometries = tuple(geometry for geometry, _ in features(raw, {"Polygon", "MultiPolygon", "Point"}, "boundary"))
    polygons = [geometry for geometry in geometries if geometry.geom_type != "Point"]
    require(bool(polygons), "Administrative boundary is missing its polygons.")
    return unary_union(polygons), geometries


def graph(raw, role):
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    xml = ElementTree.fromstring(raw)
    graphs = xml.findall(f"{ns}graph")
    require(len(graphs) == 1 and graphs[0].get("edgedefault") == "directed",
            f"Expected a directed GraphML graph: {role}")
    node_ids = set()
    for element in graphs[0].findall(f"{ns}node"):
        node = integer(int(element.attrib["id"]), "graph node ID")
        require(node not in node_ids, f"Duplicate graph node: {role}")
        node_ids.add(node)
    for element in xml.iter(f"{ns}edge"):
        direction = element.get("directed")
        if direction is not None:
            # XSD boolean allows surrounding XML whitespace, including referenced tabs and line breaks.
            direction = direction.strip(" \t\r\n")
            require(direction in ("true", "1", "false", "0"), f"Invalid GraphML edge direction boolean: {role}")
            require(direction in ("true", "1"), f"Undirected GraphML edge override in directed graph: {role}")
    edges = set()
    for element in graphs[0].findall(f"{ns}edge"):
        u, v, key = (int(element.attrib[field]) for field in ("source", "target", "id"))
        integer(key, "edge key", low=0)
        require(u in node_ids and v in node_ids and (u, v, key) not in edges,
                f"Invalid or duplicate GraphML edge: {role}")
        edges.add((u, v, key))
    g = nx.read_graphml(BytesIO(raw), node_type=int, edge_key_type=int, force_multigraph=True)
    require(g.is_directed() and g.is_multigraph() and set(g) == node_ids and set(g.edges(keys=True)) == edges
            and bool(edges), f"Invalid directed multigraph: {role}")
    require(CRS.from_user_input(g.graph["crs"]).to_epsg() == 4326, f"Invalid GraphML CRS: {role}")
    for data in g.nodes.values():
        coordinates(float(data["x"]), float(data["y"]))
    for edge, data in g.edges.items():
        require(float(data["length"]) > 0 and isfinite(float(data["length"])), f"Invalid edge length: {role}")
        for key in ("travel_time", "speed_kph"):
            value = number(float(data[key]), key, nonnegative=True)
            require(key != "speed_kph" or value > 0, f"Invalid edge speed: {role}")
        if "geometry" in data:
            verify_edge_geometry(from_wkt(data["geometry"]), g, edge)
    return g


def graph_edge_geometry(graph, edge):
    raw_geometry = graph.edges[edge].get("geometry")
    if raw_geometry is not None:
        return from_wkt(raw_geometry)
    return LineString([tuple(float(graph.nodes[node][axis]) for axis in ("x", "y")) for node in edge[:2]])


def verify_edge_geometry(geometry, graph, edge):
    require(geometry.geom_type in ("LineString", "MultiLineString") and not geometry.is_empty
            and geometry.is_valid and not geometry.has_z and not geometry.has_m, "Invalid 2D road edge geometry.")
    points = get_coordinates(geometry)
    for lon, lat in points:
        coordinates(float(lon), float(lat))
    first, last = (tuple(float(graph.nodes[node][axis]) for axis in ("x", "y")) for node in edge[:2])
    endpoints = points[[0, -1]]
    require(np.allclose(endpoints, [first, last], rtol=0, atol=ROAD_COORD_TOLERANCE)
            or np.allclose(endpoints, [last, first], rtol=0, atol=ROAD_COORD_TOLERANCE),
            "Road geometry endpoints disagree with graph nodes.")


def verify_roads(contents):
    full, routable = (graph(contents[role], role) for role in ("graph_full", "graph_routable"))
    largest_size = max(map(len, nx.strongly_connected_components(full)))
    subset = full.subgraph(routable.nodes)
    require(len(routable) == largest_size and nx.is_strongly_connected(routable)
            and set(subset) == set(routable) and set(subset.edges(keys=True)) == set(routable.edges(keys=True)),
            "Routable graph is not an induced largest strongly connected component.")
    require(all(full.nodes[node] == data for node, data in routable.nodes(data=True))
            and all(full.edges[edge] == data for edge, data in routable.edges.items()),
            "Routable graph node or edge attributes differ from the full graph.")
    edge_geometries = {}
    for geometry, props in features(contents["roads"], {"LineString", "MultiLineString"}, "roads"):
        edge = tuple(integer(props[key], key, low=0 if key == "key" else 1) for key in ("u", "v", "key"))
        require(edge not in edge_geometries and edge in full.edges, "Invalid or duplicate road GeoJSON edge.")
        require(type(props["oneway"]) is bool and str(props["oneway"]).lower() == str(full.edges[edge]["oneway"]).lower(),
                "Road oneway attribute disagrees with the graph.")
        for weight in ("length", "speed_kph", "travel_time"):
            require(isclose(number(props[weight], weight, nonnegative=True), float(full.edges[edge][weight]),
                            rel_tol=1e-12, abs_tol=1e-9), f"Road weight differs from GraphML: {weight}")
        verify_edge_geometry(geometry, full, edge)
        expected = graph_edge_geometry(full, edge)
        require(geometry.equals_exact(expected, tolerance=ROAD_COORD_TOLERANCE, normalize=True),
                f"Road GeoJSON geometry differs from the complete GraphML edge geometry: {edge}")
        edge_geometries[edge] = expected
    require(edge_geometries.keys() == set(full.edges(keys=True)), "Road GeoJSON is missing graph edges.")
    return full, routable, edge_geometries


def metric_points(pairs):
    lon, lat = np.asarray(list(pairs)).T
    return np.column_stack(METRIC.transform(lon, lat, errcheck=True))


def verify_platform_nodes(platforms, full, routable):
    locations = metric_points((row[2], row[3]) for row in platforms)
    for position, g in ((4, full), (5, routable)):
        nodes = list(g.nodes)
        points = metric_points((float(g.nodes[n]["x"]), float(g.nodes[n]["y"])) for n in nodes)
        minimum, _ = cKDTree(points).query(locations)
        index = {node: i for i, node in enumerate(nodes)}
        for row, point, expected in zip(platforms, locations, minimum, strict=True):
            require(row[position] in index, "A platform references a missing nearest_node or routing_node.")
            actual = np.linalg.norm(point - points[index[row[position]]])
            require(isclose(actual, expected, rel_tol=0, abs_tol=METRIC_TOLERANCE),
                    "Platform node is not a nearest node in its graph.")
            if position == 5:
                require(isclose(actual, row[9], rel_tol=0, abs_tol=METRIC_TOLERANCE),
                        "Incorrect routing node distance.")
                require(row[6] == (row[4] in routable), "Incorrect nearest_node_in_scc flag.")


def verify_platform_road_distances(platforms, edge_geometries, routable):
    locations = points(metric_points((row[2], row[3]) for row in platforms))
    edges = list(edge_geometries)
    projected = transform(list(edge_geometries.values()), METRIC.transform, interleaved=False)
    routable_edges = [geometry for edge, geometry in zip(edges, projected, strict=True) if edge in routable.edges]
    for field, position, geometries in (("road_distance_m", 7, projected),
                                        ("routable_road_distance_m", 8, routable_edges)):
        indices, distances = STRtree(geometries).query_nearest(locations, all_matches=False, return_distance=True)
        for index, distance in zip(indices[0], distances, strict=True):
            row = platforms[index]
            require(isclose(distance, row[position], rel_tol=0, abs_tol=METRIC_TOLERANCE),
                    f"Incorrect {field} for platform {row[0]}.")


def verify_kml(raw, platforms):
    namespace = "{http://www.opengis.net/kml/2.2}"
    root = ElementTree.fromstring(raw)
    require(root.tag == namespace + "kml", "Expected KML 2.2 source.")
    records = []
    for placemark in root.iter(namespace + "Placemark"):
        point = placemark.findtext(f".//{namespace}Point/{namespace}coordinates")
        if point is None:
            continue
        parts = [float(value) for value in point.strip().split(",")]
        require(len(parts) in (2, 3) and all(map(isfinite, parts)), "Invalid KML source position.")
        records.append((placemark.findtext(namespace + "name"), coordinates(*parts[:2])))
    require(len(records) == len(platforms), "KML point count disagrees with the platform export.")
    for identifier, (name, pair) in enumerate(records, 1):
        row = platforms[identifier - 1]
        require(row[0] == identifier and row[1] == name and np.allclose(row[2:4], pair, rtol=0, atol=1e-10),
                "KML and platform export identities or locations differ.")
