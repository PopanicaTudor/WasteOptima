"""Verify the clipped raster against its pinned source grid and positive cell points."""

from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from math import floor, isfinite

import numpy as np
from affine import Affine
from pyproj import CRS, Transformer
from rasterio.io import MemoryFile
from rasterio.mask import mask
from shapely import transform, union_all
from shapely.geometry import box, mapping

from .gis_manifest import canonical_bytes, exact_keys, require, sha256


BIGINT_MAX = 2**63 - 1
QUANTUM = Decimal("0.000000000001")


def quantize_population(value):
    with localcontext() as context:
        context.prec = 50
        require(value.is_finite() and 0 < value < Decimal("100000000"), "Invalid population estimate.")
        result = value.quantize(QUANTUM, rounding=ROUND_HALF_EVEN)
        require(0 < result < Decimal("100000000"), "Population does not fit NUMERIC(20,12).")
        return result


def population_total(values):
    with localcontext() as context:
        context.prec = 50
        return sum(values, Decimal("0.000000000000"))


def cell_id(row, col, width, height):
    require(all(type(value) is int for value in (row, col, width, height))
            and width > 0 and height > 0 and 0 <= row < height and 0 <= col < width,
            "Source raster indices are out of bounds.")
    require(width * height <= BIGINT_MAX, "Source raster cell ID exceeds BIGINT.")
    return 1 + row * width + col


def _specification(raster):
    require(raster.driver == "GTiff" and raster.count == 1 and raster.crs is not None
            and raster.crs.is_projected, "Expected a projected single-band GeoTIFF.")
    transform = list(raster.transform)[:6]
    require(all(map(isfinite, transform)) and transform[0] > 0 and transform[4] < 0
            and transform[1] == transform[3] == 0, "Invalid north-up raster affine transform.")
    require(raster.nodata is None or isfinite(raster.nodata), "Unsupported raster NoData value.")
    return {
        "crs": raster.crs.to_string(), "affine": [str(value) for value in transform],
        "width": raster.width, "height": raster.height,
        "nodata": None if raster.nodata is None else str(raster.nodata),
        "resolution": [str(value) for value in raster.res],
    }


def _grid_for_clip(clip, source_grid):
    exact_keys(source_grid, {"crs", "affine", "width", "height", "nodata", "resolution",
                              "grid_sha256", "clip_offset", "clip_nodata"}, "Invalid source grid metadata.")
    width, height = source_grid["width"], source_grid["height"]
    cell_id(0, 0, width, height)
    source = {key: value for key, value in source_grid.items() if key not in ("grid_sha256", "clip_offset", "clip_nodata")}
    require(sha256(canonical_bytes(source)) == source_grid["grid_sha256"], "Source grid identity does not match.")
    require(isinstance(source["affine"], list) and len(source["affine"]) == 6
            and all(isinstance(value, str) for value in source["affine"])
            and isinstance(source["resolution"], list) and len(source["resolution"]) == 2
            and all(isinstance(value, str) for value in source["resolution"])
            and (source["nodata"] is None or isinstance(source["nodata"], str)),
            "Invalid source grid numeric metadata.")
    specification = _specification(clip)
    affine = Affine(*map(float, source["affine"]))
    require(all(map(isfinite, list(affine)[:6])) and affine.a > 0 and affine.e < 0
            and affine.b == affine.d == 0, "Invalid source affine transform.")
    require(source["nodata"] is None or isfinite(float(source["nodata"])), "Invalid source NoData value.")
    require(source["crs"] == specification["crs"] and source["resolution"] == specification["resolution"]
            and [float(value) for value in source["resolution"]] == [affine.a, -affine.e]
            and source_grid["clip_nodata"] == specification["nodata"], "Source grid CRS, resolution or NoData mismatch.")
    offsets = source_grid["clip_offset"]
    exact_keys(offsets, {"row", "col"}, "Invalid raster clip offsets.")
    row, col = offsets["row"], offsets["col"]
    cell_id(row, col, width, height)
    cell_id(row + clip.height - 1, col + clip.width - 1, width, height)
    require((affine @ Affine.translation(col, row)).almost_equals(clip.transform, precision=1e-7),
            "Clip affine does not agree with the source grid and offsets.")
    return affine


def _derive_grid(source, clip):
    spec = _specification(source)
    offsets = (~source.transform) @ (clip.transform.c, clip.transform.f)
    return spec | {
        "grid_sha256": sha256(canonical_bytes(spec)),
        "clip_offset": {"row": round(offsets[1]), "col": round(offsets[0])},
        "clip_nodata": _specification(clip)["nodata"],
    }


def _verify_original_clip(source, clip, clipped, valid, boundary_geometries):
    projection = Transformer.from_crs("OGC:CRS84", source.crs, always_xy=True)
    boundary = union_all(transform(boundary_geometries, projection.transform, interleaved=False))
    require(box(*source.bounds).covers(boundary), "Source raster does not fully cover the administrative boundary.")
    # Unfilled mask combines the original NoData mask with the boundary's pixel inclusion.
    original, expected_transform = mask(source, [mapping(boundary)], crop=True, filled=False,
                                        indexes=1, all_touched=False)
    require(original.shape == clipped.shape and expected_transform.almost_equals(clip.transform, precision=1e-7),
            "Clipped raster extent or alignment differs from the original clipping policy.")
    expected_valid = ~np.ma.getmaskarray(original) & np.isfinite(original.data) & (original.data >= 0)
    excluded = np.count_nonzero(expected_valid & ~valid)
    included = np.count_nonzero(valid & ~expected_valid)
    require(excluded == included == 0,
            f"Clipped raster validity mask differs from the original clip: {excluded} incorrectly excluded, "
            f"{included} incorrectly included.")
    require(np.array_equal(original.data[expected_valid].astype(np.float32), clipped.data[valid]),
            "Clipped population values differ from the original after Float32 conversion.")


def inspect_rasters(contents, source_grid, boundary_geometries):
    with MemoryFile(contents["population_clip"]) as clip_file, clip_file.open() as clip:
        clip_spec = _specification(clip)
        require(clip.dtypes == ("float32",) and clip.nodata == -9999.0,
                "The clipped raster must use the preprocessing Float32 and NoData conventions.")
        clipped = clip.read(1, masked=True)
        valid = ~np.ma.getmaskarray(clipped)
        require(np.isfinite(clipped.data[valid]).all() and (clipped.data[valid] >= 0).all(),
                "Nonfinite or negative population outside the declared NoData mask.")
        if "population_source" in contents:
            with MemoryFile(contents["population_source"]) as source_file, source_file.open() as source:
                derived = _derive_grid(source, clip)
                require(source_grid is None or source_grid == derived, "Source raster disagrees with approved grid metadata.")
                source_grid = derived
                affine = _grid_for_clip(clip, source_grid)
                _verify_original_clip(source, clip, clipped, valid, boundary_geometries)
        else:
            require(source_grid is not None, "A verified source grid is required when the original raster is absent.")
            affine = _grid_for_clip(clip, source_grid)

        offsets = source_grid["clip_offset"]
        populated = {}
        for clip_row, clip_col in zip(*np.where(valid & (clipped.data > 0)), strict=True):
            row, col = offsets["row"] + int(clip_row), offsets["col"] + int(clip_col)
            identifier = cell_id(row, col, source_grid["width"], source_grid["height"])
            populated[identifier] = (row, col, float(clipped.data[clip_row, clip_col]))
        require(bool(populated), "The population raster has no positive pixels.")
        stats = {"valid_raster_cells": int(valid.sum()), "zero_raster_cells": int(valid.sum()) - len(populated),
                 "nodata_raster_cells": int(valid.size - valid.sum())}
        return source_grid, affine, populated, clip_spec["crs"], stats


def cell_at_point(lon, lat, source_grid, transformer, inverse):
    x, y = transformer.transform(lon, lat, errcheck=True)
    col, row = inverse @ (x, y)
    require(isfinite(col) and isfinite(row) and abs(col - floor(col) - 0.5) <= 1e-6
            and abs(row - floor(row) - 0.5) <= 1e-6, "Population point is not at a source pixel center.")
    return cell_id(floor(row), floor(col), source_grid["width"], source_grid["height"])


def grid_transformer(grid):
    return Transformer.from_crs("OGC:CRS84", CRS.from_user_input(grid["crs"]), always_xy=True)
