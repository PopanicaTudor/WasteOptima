import hashlib
import math
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.etree.ElementTree import ParseError

import networkx as nx
from shapely import from_wkt
from shapely.errors import GEOSException


GRAPH_LOCATOR = "data/processed/sector6_roads_routable.graphml"


class PlanningError(ValueError):
    """A planning error safe to show in the CLI."""


def _point(x, y):
    longitude, latitude = float(x), float(y)
    if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        raise ValueError("Invalid WGS84 position")
    return longitude, latitude


def _near(left, right):
    return all(abs(a - b) <= 1e-7 for a, b in zip(left, right))


def _multipart_points(geometry, start):
    if (geometry.is_empty or geometry.has_z or geometry.has_m or not geometry.is_valid
            or any(part.is_empty for part in geometry.geoms)):
        raise PlanningError("Invalid 2D multipart road geometry.")
    parts = [tuple(_point(x, y) for x, y in part.coords) for part in geometry.geoms]
    joins = defaultdict(list)
    for index, part in enumerate(parts):
        joins[part[0]].append(index)
        joins[part[-1]].append(index)

    ends = [point for point, links in joins.items() if len(links) == 1]
    if len(ends) not in (0, 2) or any(len(links) > 2 for links in joins.values()):
        raise PlanningError("Multipart road geometry must form a single connected line.")
    # Use exact component joins. The existing tolerance applies only at OSM nodes.
    matches = (point for point in (ends or joins) if _near(point, start))
    point = min(matches, key=lambda candidate: math.dist(candidate, start), default=None)
    if point is None:
        raise PlanningError("Invalid road geometry: endpoints do not match the OSM nodes.")
    remaining = set(range(len(parts)))
    points = [point]
    while remaining:
        index = next((index for index in joins[point] if index in remaining), None)
        if index is None:
            raise PlanningError("Multipart road geometry must form a single connected line.")
        part = parts[index]
        if part[0] != point:
            part = part[::-1]
        points.extend(part[1:])
        point = part[-1]
        remaining.remove(index)
    return points


def _geometry(value, start, end):
    if value is None:
        return (start, end)
    geometry = from_wkt(value)
    if geometry.geom_type == "MultiLineString":
        points = _multipart_points(geometry, start)
    elif geometry.geom_type == "LineString" and not geometry.is_empty:
        points = tuple(_point(x, y) for x, y in geometry.coords)
    else:
        raise ValueError("Invalid edge geometry")
    if not (_near(start, points[0]) and _near(end, points[-1])):
        points = points[::-1]
    if not (_near(start, points[0]) and _near(end, points[-1])):
        raise PlanningError("Invalid road geometry: endpoints do not match the OSM nodes.")
    return (start, *points[1:-1], end)


class Roads:
    def __init__(self, source):
        if not source.is_directed() or not len(source) or str(source.graph.get("crs")).upper() != "EPSG:4326":
            raise PlanningError("Expected a nonempty directed WGS84 road graph.")
        graph = nx.MultiDiGraph()
        try:
            for node, attrs in sorted(source.nodes(data=True)):
                if type(node) is not int or node <= 0:
                    raise ValueError("Invalid OSM node")
                graph.add_node(node, point=_point(attrs["x"], attrs["y"]))
            for u, v, key, attrs in sorted(source.edges(keys=True, data=True), key=lambda edge: edge[:3]):
                length = float(attrs["length"])
                if not math.isfinite(length) or length < 0:
                    raise ValueError("Invalid edge length")
                points = _geometry(attrs.get("geometry"), graph.nodes[u]["point"], graph.nodes[v]["point"])
                graph.add_edge(u, v, key=key, length=length, points=points)
        except PlanningError:
            raise
        except (KeyError, TypeError, ValueError, GEOSException):
            raise PlanningError("Invalid road node, edge length or geometry.") from None
        self.graph = graph
        self._paths = lru_cache(maxsize=8)(self._from_node)

    def _from_node(self, node):
        return nx.single_source_dijkstra(self.graph, node, weight="length")

    def nearest(self, longitude, latitude):
        lon, lat = map(math.radians, _point(longitude, latitude))

        def distance(node):
            x, y = map(math.radians, self.graph.nodes[node]["point"])
            return (math.sin((y - lat) / 2) ** 2 + math.cos(lat) * math.cos(y) * math.sin((x - lon) / 2) ** 2, node)

        return min(self.graph, key=distance)

    def path(self, origin, destination):
        if origin not in self.graph or destination not in self.graph:
            return None
        distances, paths = self._paths(origin)
        if destination not in paths:
            return None
        nodes = paths[destination]
        points = [self.graph.nodes[origin]["point"]]
        for u, v in zip(nodes, nodes[1:]):
            edges = self.graph[u][v]
            key = min(edges, key=lambda identifier: (edges[identifier]["length"], identifier))
            points.extend(edges[key]["points"][1:])
        return distances[destination], points


def load_roads(path: Path, artifact: dict) -> Roads:
    if (artifact["relative_path"], artifact["format"], artifact["crs"]) != (GRAPH_LOCATOR, "GraphML", "EPSG:4326"):
        raise PlanningError("The simulation release lacks the expected routable graph metadata.")
    try:
        raw = path.read_bytes()
    except OSError:
        raise PlanningError("Could not read the private road graph.") from None
    if len(raw) != artifact["byte_size"] or hashlib.sha256(raw).digest() != artifact["sha256"]:
        raise PlanningError("The road graph size or SHA-256 does not match the simulation release.")
    try:
        source = nx.read_graphml(BytesIO(raw), node_type=int, edge_key_type=int, force_multigraph=True)
    except (nx.NetworkXException, ParseError, ValueError, TypeError):
        raise PlanningError("Could not parse the approved road GraphML.") from None
    return Roads(source)
