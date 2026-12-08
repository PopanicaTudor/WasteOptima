from pathlib import Path

import geopandas as gpd
import networkx as nx
import osmnx as ox

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

ox.settings.use_cache = True
ox.settings.cache_folder = BASE_DIR / "cache"
ox.settings.log_console = True
ox.settings.requests_timeout = 180

# Load administrative boundary
boundary = gpd.read_file(
    RAW_DIR / "sector6_boundary.geojson"
).to_crs("EPSG:4326")

# Create a 500-meter buffer
projected = boundary.to_crs(boundary.estimate_utm_crs())
buffered = projected.geometry.buffer(500)
polygon = buffered.to_crs("EPSG:4326").union_all()

# Download road network
print("Downloading road network...")

G = ox.graph.graph_from_polygon(
    polygon,
    network_type="drive",
    simplify=True,
    retain_all=True
)

# Calculate estimated speeds and travel times
G = ox.routing.add_edge_speeds(G, fallback=30)
G = ox.routing.add_edge_travel_times(G)

# Export GraphML
ox.io.save_graphml(
    G,
    filepath=PROCESSED_DIR / "sector6_roads.graphml"
)

# Export GeoJSON
nodes, edges = ox.convert.graph_to_gdfs(G)

road_columns = [
    "length",
    "oneway",
    "speed_kph",
    "travel_time",
    "geometry"
]

edges[road_columns].reset_index().to_file(
    PROCESSED_DIR / "sector6_roads.geojson",
    driver="GeoJSON"
)

# Calculate network statistics
largest_component = max(
    nx.strongly_connected_components(G),
    key=len
)

print("\n--- ROAD NETWORK STATISTICS ---")
print(f"Nodes: {G.number_of_nodes()}")
print(f"Edges: {G.number_of_edges()}")
print(f"Directed graph: {G.is_directed()}")
print(f"Weakly connected: {nx.is_weakly_connected(G)}")
print(f"Strongly connected: {nx.is_strongly_connected(G)}")

print(
    f"Largest strongly connected component: "
    f"{len(largest_component) / len(G) * 100:.2f}%"
)

print("\nRoad network exported successfully.")
