from pathlib import Path
import xml.etree.ElementTree as ET

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

# Load road network
G = ox.io.load_graphml(
    PROCESSED_DIR / "sector6_roads.graphml"
)

# Extract largest strongly connected component
largest_scc = max(
    nx.strongly_connected_components(G),
    key=len
)

G_routable = G.subgraph(largest_scc).copy()

# Project graphs to a metric CRS
G_projected = ox.projection.project_graph(G)

G_routable_projected = ox.projection.project_graph(
    G_routable,
    to_crs=G_projected.graph["crs"]
)

# Load collection platforms from KML
namespace = {"kml": "http://www.opengis.net/kml/2.2"}

tree = ET.parse(RAW_DIR / "collection_platforms.kml")
root = tree.getroot()

records = []

for placemark in root.findall(".//kml:Placemark", namespace):
    name = placemark.findtext("kml:name", namespaces=namespace)

    coordinates = placemark.findtext(
        ".//kml:Point/kml:coordinates",
        namespaces=namespace
    )

    if coordinates:
        lon, lat = map(
            float,
            coordinates.strip().split(",")[:2]
        )

        records.append({
            "platform_id": len(records) + 1,
            "name": name,
            "longitude": lon,
            "latitude": lat
        })

platforms = gpd.GeoDataFrame(
    records,
    geometry=gpd.points_from_xy(
        [r["longitude"] for r in records],
        [r["latitude"] for r in records]
    ),
    crs="EPSG:4326"
)

platforms = platforms.to_crs(G_projected.graph["crs"])

X = platforms.geometry.x.to_numpy()
Y = platforms.geometry.y.to_numpy()

# Find nearest road segment in the complete graph
_, road_distances = ox.distance.nearest_edges(
    G_projected, X, Y, return_dist=True
)

# Find nearest road segment in the routable component
_, routable_distances = ox.distance.nearest_edges(
    G_routable_projected, X, Y, return_dist=True
)

# Find nearest nodes
all_nodes = ox.distance.nearest_nodes(
    G_projected, X, Y
)

routing_nodes, node_distances = ox.distance.nearest_nodes(
    G_routable_projected, X, Y, return_dist=True
)

platforms["nearest_node"] = all_nodes
platforms["routing_node"] = routing_nodes
platforms["road_distance_m"] = road_distances
platforms["routable_road_distance_m"] = routable_distances
platforms["routing_node_distance_m"] = node_distances

platforms["nearest_node_in_scc"] = [
    node in largest_scc for node in all_nodes
]

# Statistics
print("\n--- PLATFORM ACCESSIBILITY ---")

print(f"Total platforms: {len(platforms)}")

print(f"Routable graph nodes: {len(G_routable)}")

print(
    "Routable graph strongly connected:",
    nx.is_strongly_connected(G_routable)
)

print(
    "Platforms with nearest node in main SCC:",
    platforms["nearest_node_in_scc"].sum()
)

print(
    f"Mean distance to routable road: "
    f"{np.mean(routable_distances):.2f} m"
)

print(
    f"Median distance to routable road: "
    f"{np.median(routable_distances):.2f} m"
)

print(
    f"Maximum distance to routable road: "
    f"{np.max(routable_distances):.2f} m"
)

for threshold in [25, 50, 100, 200]:
    count = np.sum(routable_distances <= threshold)
    print(f"Platforms within {threshold} m: {count}")

print("\n--- PLATFORMS REQUIRING REVIEW ---")

print(
    platforms.loc[
        platforms["routable_road_distance_m"] > 100,
        ["name", "routable_road_distance_m"]
    ].to_string(index=False)
)

# Export validated platform associations
platforms.to_crs("EPSG:4326").to_file(
    PROCESSED_DIR / "collection_platforms.geojson",
    driver="GeoJSON"
)

# Export routable graph
ox.io.save_graphml(
    G_routable,
    filepath=PROCESSED_DIR / "sector6_roads_routable.graphml"
)

# Test routing between distant platforms
print("\n--- ROUTING TEST ---")

origin = int(platforms.iloc[0]["routing_node"])

# Select a destination farthest from the first platform
destination_index = platforms.geometry.distance(
    platforms.geometry.iloc[0]
).idxmax()

destination = int(
    platforms.loc[destination_index, "routing_node"]
)

for start, end in [(origin, destination), (destination, origin)]:
    route = nx.shortest_path(
        G_routable,
        start,
        end,
        weight="length"
    )

    distance = nx.shortest_path_length(
        G_routable,
        start,
        end,
        weight="length"
    )

    print(f"Route: {start} -> {end}")
    print(f"Distance: {distance / 1000:.2f} km")
    print(f"Route nodes: {len(route)}")

print("\nValidation completed successfully.")
