from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import xy
from scipy.spatial import cKDTree

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"

# Load collection platforms
platforms = gpd.read_file(
    PROCESSED_DIR / "collection_platforms.geojson"
).reset_index(drop=True)

# Use a local metric coordinate system
METRIC_CRS = "EPSG:32635"

platforms_metric = platforms.to_crs(METRIC_CRS)

# Load population raster
with rasterio.open(
    PROCESSED_DIR / "sector6_population.tif"
) as src:

    raster = src.read(1, masked=True)

    valid = (
        ~np.ma.getmaskarray(raster)
        & np.isfinite(raster.data)
        & (raster.data > 0)
    )

    rows, cols = np.where(valid)

    populations = raster.data[rows, cols].astype(np.float64)

    xs, ys = xy(
        src.transform,
        rows,
        cols,
        offset="center"
    )

    cells = gpd.GeoDataFrame(
        {"population": populations},
        geometry=gpd.points_from_xy(xs, ys),
        crs=src.crs
    )

# Transform population cells to metric CRS
cells = cells.to_crs(METRIC_CRS)

# Build spatial index
platform_coordinates = np.column_stack((
    platforms_metric.geometry.x,
    platforms_metric.geometry.y
))

cell_coordinates = np.column_stack((
    cells.geometry.x,
    cells.geometry.y
))

tree = cKDTree(platform_coordinates)

# Assign each population cell to its nearest platform
distances, indices = tree.query(cell_coordinates)

cells["platform_id"] = (
    platforms["platform_id"].to_numpy()[indices]
)

cells["distance_to_platform_m"] = distances

# Aggregate population per platform
served_population = np.bincount(
    indices,
    weights=populations,
    minlength=len(platforms)
)

assigned_cells = np.bincount(
    indices,
    minlength=len(platforms)
)

platforms["estimated_served_population"] = served_population
platforms["assigned_population_cells"] = assigned_cells

# Validate population conservation
total_population = populations.sum()
assigned_population = served_population.sum()

assert np.isclose(total_population, assigned_population)

# Statistics
print("\n--- POPULATION ASSIGNMENT ---")
print(f"Total platforms: {len(platforms)}")
print(f"Populated cells: {len(cells)}")
print(f"Total population: {total_population:,.2f}")
print(f"Assigned population: {assigned_population:,.2f}")

print(
    f"Mean population per platform: "
    f"{served_population.mean():.2f}"
)

print(
    f"Median population per platform: "
    f"{np.median(served_population):.2f}"
)

print(
    f"Maximum population per platform: "
    f"{served_population.max():.2f}"
)

print(
    f"Platforms without assigned population: "
    f"{np.sum(served_population == 0)}"
)

print("\n--- SERVICE COVERAGE ---")

weighted_distance = np.average(
    distances,
    weights=populations
)

print(
    f"Population-weighted mean distance: "
    f"{weighted_distance:.2f} m"
)

print(
    f"Maximum distance to nearest platform: "
    f"{distances.max():.2f} m"
)

for threshold in [100, 200, 300, 500, 1000]:

    covered_population = populations[
        distances <= threshold
    ].sum()

    percentage = (
        covered_population / total_population * 100
    )

    print(
        f"Population within {threshold} m: "
        f"{covered_population:,.0f} ({percentage:.2f}%)"
    )

print("\n--- TOP 10 PLATFORMS BY POPULATION ---")

print(
    platforms.nlargest(
        10,
        "estimated_served_population"
    )[
        ["name", "estimated_served_population"]
    ].to_string(index=False)
)

# Export enriched collection platforms
platforms.to_crs("EPSG:4326").to_file(
    PROCESSED_DIR / "collection_platforms_population.geojson",
    driver="GeoJSON"
)

# Export population cells as point features
cells.to_crs("EPSG:4326").to_file(
    PROCESSED_DIR / "population_cells.geojson",
    driver="GeoJSON"
)

print("\nPopulation assignment completed successfully.")
