from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.mask import mask
from rasterio.features import geometry_mask
from shapely.geometry import box, mapping

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

RASTER_PATH = RAW_DIR / "ghs_population_2025_100m.tif"
BOUNDARY_PATH = RAW_DIR / "sector6_boundary.geojson"
OUTPUT_PATH = PROCESSED_DIR / "sector6_population.tif"

# Load administrative boundary
boundary = gpd.read_file(BOUNDARY_PATH)

with rasterio.open(RASTER_PATH) as src:

    print("\n--- SOURCE RASTER ---")
    print(f"CRS: {src.crs}")
    print(f"Width: {src.width}")
    print(f"Height: {src.height}")
    print(f"Resolution: {src.res}")
    print(f"NoData: {src.nodata}")

    # Transform boundary to raster CRS
    boundary = boundary.to_crs(src.crs)
    polygon = boundary.geometry.union_all()

    # Verify raster coverage
    if not box(*src.bounds).covers(polygon):
        raise ValueError(
            "Source raster does not fully cover Sector 6."
        )

    print("Sector 6 fully covered: True")

    # Clip raster to administrative boundary
    clipped, transform = mask(
        src,
        [mapping(polygon)],
        crop=True,
        filled=False,
        indexes=1,
        all_touched=False
    )

    inside = geometry_mask(
        [mapping(polygon)],
        out_shape=clipped.shape,
        transform=transform,
        invert=True,
        all_touched=False
    )

    # Validate population values
    data = clipped.data
    valid = (
        inside
        & ~np.ma.getmaskarray(clipped)
        & np.isfinite(data)
        & (data >= 0)
    )

    values = data[valid]

    if values.size == 0:
        raise ValueError("No valid population cells found.")

    populated_cells = values[values > 0]

    # Calculate statistics
    total_population = np.sum(values, dtype=np.float64)

    print("\n--- SECTOR 6 POPULATION STATISTICS ---")
    print(f"Raster width: {clipped.shape[1]}")
    print(f"Raster height: {clipped.shape[0]}")
    print(f"Cells inside boundary: {inside.sum()}")
    print(f"Valid cells: {values.size}")
    print(f"Invalid cells inside boundary: {(inside & ~valid).sum()}")
    print(f"Populated cells: {populated_cells.size}")
    print(f"Unpopulated cells: {np.sum(values == 0)}")
    print(f"Estimated population: {total_population:,.0f}")
    print(f"Mean population per cell: {np.mean(values):.2f}")
    print(f"Maximum population per cell: {np.max(values):.2f}")

    # Prepare output raster
    nodata = -9999.0

    output = np.full(
        clipped.shape,
        nodata,
        dtype=np.float32
    )

    output[valid] = data[valid]

    profile = src.profile.copy()

    profile.update({
        "driver": "GTiff",
        "height": clipped.shape[0],
        "width": clipped.shape[1],
        "transform": transform,
        "count": 1,
        "dtype": "float32",
        "nodata": nodata,
        "compress": "deflate"
    })

    # Export clipped raster
    with rasterio.open(OUTPUT_PATH, "w", **profile) as dst:
        dst.write(output, 1)

print(f"\nOutput file: {OUTPUT_PATH}")
print("Population grid exported successfully.")
