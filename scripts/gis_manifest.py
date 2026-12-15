"""Versioned manifest, path confinement, and exact-byte artifact verification."""

import hashlib
import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath


class ValidationError(ValueError):
    pass


VERSION = 1
# Path conventions belong to the inventory version. Root is the repository (or its mounted subset).
REQUIRED = {
    "boundary": ("data/raw/sector6_boundary.geojson", "GeoJSON", "OGC:CRS84", "longitude,latitude"),
    "platforms": ("data/processed/collection_platforms.geojson", "GeoJSON", "OGC:CRS84", "longitude,latitude"),
    "platforms_enriched": ("data/processed/collection_platforms_population.geojson", "GeoJSON", "OGC:CRS84", "longitude,latitude"),
    "population_cells": ("data/processed/population_cells.geojson", "GeoJSON", "OGC:CRS84", "longitude,latitude"),
    "population_clip": ("data/processed/sector6_population.tif", "GeoTIFF", None, "x,y"),
    "roads": ("data/processed/sector6_roads.geojson", "GeoJSON", "OGC:CRS84", "longitude,latitude"),
    "graph_full": ("data/processed/sector6_roads.graphml", "GraphML", "EPSG:4326", "longitude,latitude"),
    "graph_routable": ("data/processed/sector6_roads_routable.graphml", "GraphML", "EPSG:4326", "longitude,latitude"),
}
OPTIONAL = {
    "platforms_source": ("data/raw/collection_platforms.kml", "KML", "EPSG:4326", "longitude,latitude,altitude"),
    "population_source": ("data/raw/ghs_population_2025_100m.tif", "GeoTIFF", None, "x,y"),
}
INVENTORY = REQUIRED | OPTIONAL
NORMALIZATION = {
    "cell_id": "1 + source_row * source_width + source_col",
    "population": "GeoJSON decimal token, ROUND_HALF_EVEN, scale 12",
    "coordinates_and_distances": "finite IEEE-754 binary64, canonical hexadecimal, signed zero normalized",
    "baseline_metric_crs": "EPSG:32635",
}


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValidationError(f"Nonfinite JSON number: {value}")


def parse_json(raw, **kwargs):
    try:
        return json.loads(raw, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant, **kwargs)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValidationError("Invalid UTF-8 JSON document.") from error


def exact_keys(obj, keys, message):
    require(isinstance(obj, dict) and obj.keys() == set(keys), message)


def canonical_bytes(document):
    # Scientific decimals in manifests are strings, never JSON floating point.
    def check(value):
        if isinstance(value, dict):
            for key, item in value.items():
                require(isinstance(key, str), "Canonical JSON requires string keys.")
                check(item)
        elif isinstance(value, (tuple, list)):
            for item in value:
                check(item)
        else:
            require(type(value) in (str, int, bool, type(None)), "Use a decimal string for manifest numbers.")

    check(document)
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def is_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def fingerprint(manifest):
    body = {key: value for key, value in manifest.items() if key != "fingerprint"}
    body["artifacts"] = sorted(body["artifacts"], key=lambda artifact: artifact["role"])
    return sha256(canonical_bytes(body))


def resolve_artifact(root, locator, *, optional=False):
    require(isinstance(locator, str) and locator and "\\" not in locator and ":" not in locator,
            "Artifact locator must be repository-relative POSIX path.")
    path = PurePosixPath(locator)
    require(not path.is_absolute() and not PureWindowsPath(locator).drive and
            not any(part in ("", ".", "..") for part in locator.split("/")),
            "Artifact locator must be repository-relative without traversal.")
    base = Path(root).resolve(strict=True)
    target = (base / path).resolve()
    require(target.is_relative_to(base), f"Artifact escapes the GIS root: {locator}")
    if optional and not target.exists():
        return None
    require(target.is_file(), f"Missing required or approved artifact: {locator}")
    return target


def artifact_bytes(root, *, manifest=None, required_only=False):
    """Hold verified bytes in memory so parsers cannot reopen replaced source paths."""
    expected = {entry["role"]: entry for entry in manifest["artifacts"]} if manifest else None
    entries = []
    contents = {}
    for role, (locator, kind, crs, axes) in sorted(INVENTORY.items()):
        if role in OPTIONAL and (required_only or (expected is not None and role not in expected)):
            continue
        path = resolve_artifact(root, locator, optional=expected is None and role in OPTIONAL)
        if path is None:
            continue
        data = path.read_bytes()
        require(bool(data), f"Artifact is empty: {role}")
        entry = {
            "role": role, "path": locator, "format": kind, "crs": crs, "axis_order": axes,
            "byte_size": len(data), "sha256": sha256(data), "required": role in REQUIRED,
        }
        if expected is not None:
            approved = expected[role]
            require(entry["byte_size"] == approved["byte_size"], f"Artifact byte length changed: {role}")
            require(entry["sha256"] == approved["sha256"], f"Artifact SHA-256 changed: {role}")
        entries.append(entry)
        contents[role] = data
    return entries, contents


def validate_manifest_structure(manifest):
    exact_keys(manifest, {"manifest_version", "version_label", "artifacts", "source_grid", "provenance",
                          "normalization", "records", "fingerprint"}, "Unsupported manifest structure.")
    require(type(manifest["manifest_version"]) is int and manifest["manifest_version"] == VERSION,
            "Unsupported manifest version.")
    label = manifest["version_label"]
    require(isinstance(label, str) and label.strip() == label and label, "Invalid release label.")
    require(manifest["normalization"] == NORMALIZATION, "Unsupported normalization rules.")
    require(isinstance(manifest["provenance"], dict), "Provenance must be a JSON object.")
    artifacts = manifest["artifacts"]
    require(isinstance(artifacts, list), "Invalid artifact inventory.")
    seen = set()
    for entry in artifacts:
        exact_keys(entry, {"role", "path", "format", "crs", "axis_order", "byte_size", "sha256", "required"},
                   "Invalid artifact entry.")
        role = entry["role"]
        require(isinstance(role, str) and role in INVENTORY and role not in seen,
                "Invalid or duplicate artifact role.")
        seen.add(role)
        locator, kind, crs, axes = INVENTORY[role]
        require(entry["path"] == locator and entry["format"] == kind and entry["axis_order"] == axes
                and entry["required"] is (role in REQUIRED), f"Invalid artifact inventory for {role}.")
        declared_crs = entry["crs"]
        require((declared_crs == crs) if crs else isinstance(declared_crs, str) and bool(declared_crs),
                f"Invalid artifact CRS for {role}.")
        require(type(entry["byte_size"]) is int and entry["byte_size"] > 0 and is_sha(entry["sha256"]),
                f"Invalid artifact size or SHA-256 for {role}.")
    require(REQUIRED.keys() <= seen, "Required artifact roles are missing from the manifest.")


def verify_approval(manifest, expected_fingerprint):
    validate_manifest_structure(manifest)
    require(is_sha(expected_fingerprint) and expected_fingerprint == manifest["fingerprint"] == fingerprint(manifest),
            "Approved dataset fingerprint does not match the manifest.")
