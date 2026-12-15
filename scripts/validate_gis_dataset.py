"""Read-only validation and candidate manifest generation for WasteOptima GIS releases."""

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from math import isclose
from pathlib import Path
from xml.etree.ElementTree import ParseError

import networkx as nx
import numpy as np
from pyproj.exceptions import ProjError
from rasterio.errors import RasterioError
from scipy.spatial import cKDTree
from shapely.errors import GEOSException

from .gis_geometry import (
    boundary_polygon, coordinates, features, integer, metric_points, number, verify_kml,
    verify_platform_nodes, verify_platform_road_distances, verify_roads,
)
from .gis_grid import cell_at_point, grid_transformer, inspect_rasters, population_total, quantize_population
from .gis_manifest import (
    NORMALIZATION, VERSION, ValidationError, artifact_bytes, canonical_bytes, fingerprint,
    parse_json, require, sha256, validate_manifest_structure, verify_approval,
)


@dataclass(frozen=True)
class ValidatedRelease:
    manifest: dict
    platforms: tuple
    cells: tuple
    observations: dict


def _canonical_value(value):
    if isinstance(value, Decimal):
        return format(value, ".12f")
    if type(value) is float:
        return (value or 0.0).hex()
    return value


def records_summary(platforms, cells):
    return {
        "platform_count": len(platforms),
        "cell_count": len(cells),
        "population": format(population_total(row[5] for row in cells), ".12f"),
        "platform_sha256": sha256(canonical_bytes([tuple(map(_canonical_value, row)) for row in platforms])),
        "population_cell_sha256": sha256(canonical_bytes([tuple(map(_canonical_value, row)) for row in cells])),
    }


def _platform_records(data, boundary, enriched):
    records, aggregates, declared_positions = {}, {}, {}
    role = "platforms_enriched" if enriched else "platforms"
    for geometry, p in features(data, {"Point"}, role):
        identifier = integer(p["platform_id"], "platform_id", high=2**31 - 1)
        require(identifier not in records, "Duplicate platform identifier.")
        require(isinstance(p["name"], str) and "\0" not in p["name"]
                and type(p["nearest_node_in_scc"]) is bool, "Invalid platform name or SCC indicator.")
        lon, lat = coordinates(geometry.x, geometry.y)
        declared = coordinates(p["longitude"], p["latitude"])
        declared_positions[identifier] = declared
        require(np.allclose(declared, (lon, lat), rtol=0, atol=1e-10) and boundary.covers(geometry),
                "Platform attributes disagree with its geometry or administrative boundary.")
        records[identifier] = (
            identifier, p["name"], lon, lat, integer(p["nearest_node"], "nearest_node"),
            integer(p["routing_node"], "routing_node"), p["nearest_node_in_scc"],
            number(p["road_distance_m"], "road_distance_m", nonnegative=True),
            number(p["routable_road_distance_m"], "routable_road_distance_m", nonnegative=True),
            number(p["routing_node_distance_m"], "routing_node_distance_m", nonnegative=True),
        )
        if enriched:
            number(p["estimated_served_population"], "estimated_served_population", nonnegative=True)
            aggregates[identifier] = (
                integer(p["assigned_population_cells"], "assigned_population_cells", low=0),
                Decimal(p["estimated_served_population"]),
            )
    return records, aggregates, declared_positions


def _population_records(contents, source_grid, affine, raster_rows, boundary, platforms, enriched):
    transform = grid_transformer(source_grid)
    inverse = ~affine
    records = {}
    counts = defaultdict(list)
    raw_values = defaultdict(list)
    raster_estimates = {key: quantize_population(Decimal(str(pixel[2]))) for key, pixel in raster_rows.items()}
    for geometry, props in features(contents["population_cells"], {"Point"}, "population_cells"):
        lon, lat = coordinates(geometry.x, geometry.y)
        require(boundary.covers(geometry), "Population cell lies outside the administrative boundary.")
        identifier = cell_at_point(lon, lat, source_grid, transform, inverse)
        require(identifier not in records, "Duplicate derived population cell ID.")
        require(identifier in raster_rows, "Population point does not match a positive clipped pixel.")
        row, col, raster_value = raster_rows[identifier]
        platform = integer(props["platform_id"], "baseline platform")
        require(platform in platforms, "Orphan baseline population assignment.")
        population = props["population"]
        require(type(population) in (int, Decimal), "Invalid population property type.")
        raw_value = Decimal(population)
        estimate = quantize_population(raw_value)
        require(float(raw_value) == raster_value
                and estimate == raster_estimates[identifier],
                "Population GeoJSON value disagrees with the positive raster pixel.")
        distance = number(props["distance_to_platform_m"], "baseline distance", nonnegative=True)
        records[identifier] = (identifier, row, col, lon, lat, estimate, platform, distance)
        counts[platform].append(estimate)
        raw_values[platform].append(raw_value)

    require(records.keys() == raster_rows.keys(), "Global conservation requires every positive clipped raster pixel.")
    ordered = tuple(records[key] for key in sorted(records))
    target_points = metric_points((platforms[key][2], platforms[key][3]) for key in platforms)
    coordinates_by_platform = dict(zip(platforms, target_points, strict=True))
    points = metric_points((row[3], row[4]) for row in ordered)
    minimum, _ = cKDTree(target_points).query(points)
    for row, point, expected in zip(ordered, points, minimum, strict=True):
        distance = np.linalg.norm(point - coordinates_by_platform[row[6]])
        require(isclose(distance, expected, abs_tol=1e-6) and isclose(distance, row[7], abs_tol=1e-6),
                "Baseline assignment or EPSG:32635 distance disagrees with the nearest platform.")
    # Enriched sums come from binary64 preprocessing. Stored conservation uses only quantized decimals.
    total = population_total(row[5] for row in ordered)
    require(total == population_total(raster_estimates.values())
            and total == population_total(population_total(values) for values in counts.values()),
            "Global quantized population does not conserve.")
    # Compare legacy binary aggregates against the original decimal estimates before quantization.
    for identifier, (expected_count, expected_population) in enriched.items():
        values = counts[identifier]
        raw_total = population_total(raw_values[identifier])
        require(expected_count == len(values) and isclose(raw_total, expected_population, rel_tol=1e-12, abs_tol=1e-9),
                f"Enriched platform counts or population differ for platform {identifier}.")
    require(isclose(total, population_total(value for _, value in enriched.values()), rel_tol=1e-12, abs_tol=1e-9),
            "Global enriched population does not conserve.")
    return ordered, sum(bool(values) for values in counts.values())


def _validate(root, *, version_label, source_grid, provenance, approved=None, required_only=False):
    inventory, contents = artifact_bytes(root, manifest=approved, required_only=required_only)
    boundary, boundary_geometries = boundary_polygon(contents["boundary"])
    platforms, _, declared = _platform_records(contents["platforms"], boundary, False)
    enriched, aggregates, enriched_declared = _platform_records(contents["platforms_enriched"], boundary, True)
    require(platforms == enriched and declared == enriched_declared,
            "Base and enriched platform IDs, coordinates or common attributes differ.")
    platform_rows = tuple(platforms[key] for key in sorted(platforms))
    full, routable, edge_geometries = verify_roads(contents)
    verify_platform_nodes(platform_rows, full, routable)
    verify_platform_road_distances(platform_rows, edge_geometries, routable)
    if "platforms_source" in contents:
        verify_kml(contents["platforms_source"], platform_rows)
    grid, affine, raster_rows, clip_crs, stats = inspect_rasters(contents, source_grid, boundary_geometries)
    for entry in inventory:
        if entry["role"] in ("population_clip", "population_source"):
            entry["crs"] = clip_crs
    cells, receiving = _population_records(contents, grid, affine, raster_rows, boundary, platforms, aggregates)
    manifest = {
        "manifest_version": VERSION, "version_label": version_label,
        "artifacts": inventory, "source_grid": grid, "provenance": provenance,
        "normalization": NORMALIZATION, "records": records_summary(platform_rows, cells),
    }
    manifest["fingerprint"] = fingerprint(manifest)
    if approved is not None:
        require(manifest["artifacts"] == sorted(approved["artifacts"], key=lambda item: item["role"])
                and manifest["records"] == approved["records"]
                and manifest["fingerprint"] == approved["fingerprint"], "Verified GIS content does not match the approved manifest.")
    return ValidatedRelease(manifest, platform_rows, cells, stats | {
        "receiving_platforms": receiving, "platforms_without_baseline": len(platforms) - receiving,
        "full_nodes": len(full), "full_edges": full.number_of_edges(),
        "routable_nodes": len(routable), "routable_edges": routable.number_of_edges(),
        "nearest_node_outside_scc": sum(not row[6] for row in platform_rows),
        "platforms_over_100m_from_routable_road": sum(row[8] > 100 for row in platform_rows),
        "max_routable_road_distance_m": max(row[8] for row in platform_rows),
        "missing_routing_nodes": 0, "duplicate_identifiers": 0, "orphan_baselines": 0,
    })


def _validate_input(root, **kwargs):
    try:
        return _validate(root, **kwargs)
    except ValidationError:
        raise
    except (OSError, KeyError, TypeError, ValueError, OverflowError, RasterioError, ProjError,
            GEOSException, ParseError, nx.NetworkXException) as error:
        raise ValidationError(f"Invalid GIS input ({type(error).__name__}): {error}") from error


def generate_candidate(root, version_label, *, source_grid=None, provenance=None, required_only=False):
    release = _validate_input(root, version_label=version_label, source_grid=source_grid,
                              provenance={} if provenance is None else provenance, required_only=required_only)
    validate_manifest_structure(release.manifest)
    return release


def validate_approved(root, manifest, expected_fingerprint):
    verify_approval(manifest, expected_fingerprint)
    return _validate_input(root, version_label=manifest["version_label"], source_grid=manifest["source_grid"],
                           provenance=manifest["provenance"], approved=manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    subparsers = parser.add_subparsers(dest="action", required=True)
    candidate = subparsers.add_parser("candidate")
    candidate.add_argument("--label", required=True)
    candidate.add_argument("--output", type=Path, required=True)
    candidate.add_argument("--grid-file", type=Path, help="Previously verified source grid metadata JSON.")
    candidate.add_argument("--provenance-file", type=Path)
    candidate.add_argument("--required-only", action="store_true")
    verify = subparsers.add_parser("verify")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--fingerprint", required=True)
    args = parser.parse_args()
    try:
        if args.action == "candidate":
            output = args.output.resolve()
            require(not output.is_relative_to(Path(__file__).resolve().parents[1]),
                    "Write the private manifest outside the repository.")
            grid = parse_json(args.grid_file.read_bytes()) if args.grid_file else None
            provenance = parse_json(args.provenance_file.read_bytes()) if args.provenance_file else None
            release = generate_candidate(args.root, args.label, source_grid=grid, provenance=provenance,
                                         required_only=args.required_only)
            with output.open("xb") as file:
                file.write(canonical_bytes(release.manifest) + b"\n")
        else:
            release = validate_approved(args.root, parse_json(args.manifest.read_bytes()), args.fingerprint)
    except (ValidationError, OSError) as error:
        print(f"GIS validation failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"fingerprint": release.manifest["fingerprint"], **release.manifest["records"],
                      **release.observations}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
