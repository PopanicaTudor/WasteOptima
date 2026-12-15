from copy import deepcopy
from decimal import Decimal

import networkx as nx
import pytest
import rasterio
from shapely.geometry import LineString

from scripts.gis_grid import BIGINT_MAX, cell_id, quantize_population
from scripts.gis_manifest import ValidationError, canonical_bytes, fingerprint, parse_json, resolve_artifact
from scripts.tests.gis_fixture import approved, dataset, file_path, save_json
from scripts.validate_gis_dataset import generate_candidate, validate_approved


def test_candidate_and_approved_validation(dataset, approved):
    release = validate_approved(dataset, approved, approved["fingerprint"])
    assert release.manifest["records"]["population"] == "5.000000000000"
    assert [row[:3] for row in release.cells] == [(6, 1, 1), (7, 1, 2)]
    assert release.observations["receiving_platforms"] == 2
    assert release.observations["full_nodes"] == 2
    assert release.observations["full_edges"] == 2
    assert not any(entry["role"] == "platforms_source" for entry in approved["artifacts"])


def test_required_only_uses_verified_grid(dataset, approved):
    file_path(dataset, "population_source").unlink()
    release = generate_candidate(dataset, "no-original", source_grid=approved["source_grid"])
    assert len(release.manifest["artifacts"]) == 8
    assert validate_approved(dataset, release.manifest, release.manifest["fingerprint"]).cells == release.cells
    with pytest.raises(ValidationError, match="verified source grid"):
        generate_candidate(dataset, "missing-grid")


def test_required_artifact_missing(dataset):
    file_path(dataset, "roads").unlink()
    with pytest.raises(ValidationError, match="Missing required"):
        generate_candidate(dataset, "missing-roads")


@pytest.mark.parametrize(("change", "error"), [
    ("version", "version"), ("inventory", "Required"), ("duplicate", "duplicate"), ("unknown", "artifact role"),
    ("path", "inventory"), ("count", "Verified GIS content"), ("digest", "Verified GIS content"),
])
def test_bad_manifest(dataset, approved, change, error):
    if change == "version":
        approved["manifest_version"] = 2
    elif change == "inventory":
        approved["artifacts"].pop(0)
    elif change == "duplicate":
        approved["artifacts"].append(approved["artifacts"][0])
    elif change == "unknown":
        approved["artifacts"][0]["role"] = "unknown"
    elif change == "path":
        approved["artifacts"][0]["path"] = "../outside"
    elif change == "count":
        approved["records"]["platform_count"] += 1
    else:
        approved["records"]["platform_sha256"] = "0" * 64
    approved["fingerprint"] = fingerprint(approved)
    with pytest.raises(ValidationError, match=error):
        validate_approved(dataset, approved, approved["fingerprint"])


def test_canonical_identity_and_approval(dataset, approved):
    inverted = dict(reversed(list(approved.items())))
    inverted["artifacts"] = list(reversed(approved["artifacts"]))
    assert fingerprint(inverted) == approved["fingerprint"]
    assert validate_approved(dataset, inverted, approved["fingerprint"]).manifest == approved
    assert canonical_bytes(parse_json(canonical_bytes(approved))) == canonical_bytes(approved)
    with pytest.raises(ValidationError, match="fingerprint"):
        validate_approved(dataset, approved, "0" * 64)


@pytest.mark.parametrize(("edit", "error"), [("resize", "byte length"), ("same_size", "SHA-256")])
def test_mutation_after_generation(dataset, approved, edit, error):
    path = file_path(dataset, "population_cells")
    data = path.read_bytes()
    path.write_bytes(data + b"\n" if edit == "resize" else data.replace(b'"population": 2.5', b'"population": 1.5', 1))
    with pytest.raises(ValidationError, match=error):
        validate_approved(dataset, approved, approved["fingerprint"])


@pytest.mark.parametrize("locator", ["../outside", "/absolute", "C:/absolute", r"data\outside", "data/./raw", "data//raw"])
def test_dangerous_locator_rejected(dataset, locator):
    with pytest.raises(ValidationError, match="repository-relative"):
        resolve_artifact(dataset, locator)


def test_symlink_escape(dataset):
    root = dataset / "root"
    root.mkdir()
    target = dataset / "outside.txt"
    target.write_text("external", encoding="utf-8")
    try:
        (root / "link").symlink_to(target)
    except OSError:
        pytest.skip("Symlink creation unavailable.")
    with pytest.raises(ValidationError, match="escapes"):
        resolve_artifact(root, "link")


@pytest.mark.parametrize(("change", "error"), [
    ("structure", "FeatureCollection"), ("geometry", "Unsupported geometry"), ("order", "coordinate order"),
    ("nan", "Nonfinite"), ("inf", "Nonfinite"), ("missing_property", "KeyError"), ("property_type", "Invalid integer"),
    ("duplicate_platform", "Duplicate platform"), ("base_disagreement", "Base and enriched"),
    ("orphan", "Orphan baseline"), ("cell_value", "raster pixel"), ("missing_positive", "every positive"),
    ("duplicate_cell", "Duplicate derived"), ("wrong_total", "Enriched platform"), ("wrong_count", "Enriched platform"),
    ("invalid_node", "missing nearest_node or routing_node"), ("non_nearest", "not a nearest node"),
    ("misaligned_point", "pixel center"), ("wrong_baseline", "nearest platform"),
])
def test_invalid_vectors(dataset, change, error):
    role = ("population_cells" if change in {"orphan", "cell_value", "missing_positive", "duplicate_cell",
            "misaligned_point", "wrong_baseline"} else "platforms_enriched" if change in {
                "wrong_total", "wrong_count", "base_disagreement"} else "platforms")
    payload = parse_json(file_path(dataset, role).read_bytes())
    point = payload["features"][0]
    props = point["properties"]
    if change == "structure":
        payload["type"] = "Feature"
    elif change == "geometry":
        point["geometry"]["type"] = "LineString"
    elif change == "order":
        point["geometry"]["coordinates"].reverse()
    elif change in ("nan", "inf"):
        point["geometry"]["coordinates"][0] = float(change)
    elif change == "missing_property":
        props.pop("platform_id")
    elif change == "property_type":
        props["platform_id"] = True
    elif change in ("duplicate_platform", "duplicate_cell"):
        payload["features"].append(deepcopy(point))
    elif change == "base_disagreement":
        props["name"] += " changed"
    elif change in ("orphan", "wrong_baseline"):
        props["platform_id"] = 123 if change == "orphan" else 2
    elif change == "cell_value":
        props["population"] = 3.5
    elif change == "missing_positive":
        payload["features"].pop()
    elif change == "wrong_total":
        props["estimated_served_population"] = 3
    elif change == "wrong_count":
        props["assigned_population_cells"] = 2
    elif change in ("invalid_node", "non_nearest"):
        props["routing_node"] = 123 if change == "invalid_node" else 9_000_000_002
        enriched = parse_json(file_path(dataset, "platforms_enriched").read_bytes())
        enriched["features"][0]["properties"]["routing_node"] = props["routing_node"]
        save_json(dataset, "platforms_enriched", enriched)
    elif change == "misaligned_point":
        point["geometry"]["coordinates"][0] += 0.00001
    save_json(dataset, role, payload)
    with pytest.raises(ValidationError, match=error):
        generate_candidate(dataset, "invalid")


@pytest.mark.parametrize(("old", "new", "error"), [
    ('edgedefault="directed"', 'edgedefault="undirected"', "directed"),
    ('source="9000000001"', 'source="99999"', "GraphML edge"),
    ('<data key="d3">100</data>', '<data key="d3">-1</data>', "edge length"),
])
def test_invalid_graph(dataset, old, new, error):
    path = file_path(dataset, "graph_full")
    raw = path.read_text(encoding="utf-8")
    assert old in raw
    path.write_text(raw.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValidationError, match=error):
        generate_candidate(dataset, "invalid-graph")


@pytest.mark.parametrize(("override", "error"), [
    (None, None),
    (b"true", None),
    (b"1", None),
    (b" &#x9;1&#xA; ", None),
    (b"false", "Undirected GraphML edge override"),
    (b"0", "Undirected GraphML edge override"),
    (b" &#xD;0&#x9; ", "Undirected GraphML edge override"),
    (b"TRUE", "Invalid GraphML edge direction boolean"),
    (b"", "Invalid GraphML edge direction boolean"),
    (b"&#xA0;true", "Invalid GraphML edge direction boolean"),
])
def test_graphml_direction_overrides(dataset, override, error):
    path = file_path(dataset, "graph_full")
    if override is not None:
        raw = path.read_bytes()
        assert b"<edge " in raw
        path.write_bytes(raw.replace(b"<edge ", b'<edge directed="' + override + b'" ', 1))
    if error is not None:
        with pytest.raises(ValidationError, match=error):
            generate_candidate(dataset, "invalid-direction-override")
    else:
        release = generate_candidate(dataset, "valid-direction-override")
        assert release.observations["full_edges"] == release.observations["routable_edges"] == 2


def test_nested_graphml_direction_override_is_checked_before_networkx(dataset):
    path = file_path(dataset, "graph_full")
    raw = path.read_bytes()
    assert b"</node>" in raw
    nested = b'<graph edgedefault="directed"><edge source="9000000001" target="9000000002" directed="0"/></graph>'
    path.write_bytes(raw.replace(b"</node>", nested + b"</node>", 1))
    with pytest.raises(ValidationError, match="Undirected GraphML edge override"):
        generate_candidate(dataset, "nested-undirected-edge")


def test_invalid_grid_metadata_and_bigint(dataset, approved):
    grid = deepcopy(approved["source_grid"])
    grid["clip_offset"]["col"] = grid["width"]
    with pytest.raises(ValidationError, match="bounds"):
        generate_candidate(dataset, "bad-grid", source_grid=grid, required_only=True)
    with pytest.raises(ValidationError, match="disagrees"):
        generate_candidate(dataset, "different-source", source_grid=grid)
    with pytest.raises(ValidationError, match="BIGINT"):
        cell_id(0, 0, BIGINT_MAX, 2)
    assert cell_id(0, BIGINT_MAX - 1, BIGINT_MAX, 1) == BIGINT_MAX
    with pytest.raises(ValidationError, match="bounds"):
        cell_id(0, 10_000, 10_000, 10_000)


def test_reordering_preserves_normalized_ids(dataset, approved):
    payload = parse_json(file_path(dataset, "population_cells").read_bytes())
    payload["features"].reverse()
    save_json(dataset, "population_cells", payload)
    reordered = generate_candidate(dataset, approved["version_label"])
    assert approved["records"] == reordered.manifest["records"]
    assert reordered.manifest["fingerprint"] != approved["fingerprint"]


def test_rounding_policy():
    assert quantize_population(Decimal("2.1234567890125")) == Decimal("2.123456789012")
    assert quantize_population(Decimal("2.1234567890135")) == Decimal("2.123456789014")
    with pytest.raises(ValidationError, match="NUMERIC"):
        quantize_population(Decimal("0.0000000000001"))


def _edit_clipped_raster(dataset, row, col, value):
    with rasterio.open(file_path(dataset, "population_clip"), "r+") as raster:
        values = raster.read(1)
        values[row, col] = value
        raster.write(values, 1)


def test_original_clip_rejects_missing_positive_with_adjusted_exports(dataset):
    _edit_clipped_raster(dataset, 0, 0, -9999)
    cells = parse_json(file_path(dataset, "population_cells").read_bytes())
    cells["features"].pop(0)
    save_json(dataset, "population_cells", cells)
    enriched = parse_json(file_path(dataset, "platforms_enriched").read_bytes())
    enriched["features"][0]["properties"].update(assigned_population_cells=0, estimated_served_population=0)
    save_json(dataset, "platforms_enriched", enriched)
    with pytest.raises(ValidationError, match="1 incorrectly excluded, 0 incorrectly included"):
        generate_candidate(dataset, "missing-interior-positive")


@pytest.mark.parametrize(("row", "col", "replacement", "error"), [
    (1, 0, -9999, "1 incorrectly excluded, 0 incorrectly included"),
    (1, 2, 9, "0 incorrectly excluded, 1 incorrectly included"),
    (1, 1, 0, "0 incorrectly excluded, 1 incorrectly included"),
    (0, 0, 3.5, "differ from the original after Float32 conversion"),
])
def test_original_clip_rejects_incorrect_mask_or_conversion(dataset, row, col, replacement, error):
    _edit_clipped_raster(dataset, row, col, replacement)
    with pytest.raises(ValidationError, match=error):
        generate_candidate(dataset, "mismatched-clip")


def test_original_clip_rejects_truncated_extent(dataset):
    path = file_path(dataset, "population_clip")
    with rasterio.open(path) as raster:
        profile = raster.profile.copy()
        values = raster.read(1)[:, :2]
    with rasterio.open(path, "w", **(profile | {"width": 2})) as raster:
        raster.write(values, 1)
    with pytest.raises(ValidationError, match="extent or alignment"):
        generate_candidate(dataset, "truncated-clip")


def test_original_clip_preserves_zero_and_legitimate_source_nodata(dataset):
    release = generate_candidate(dataset, "complete-clip")
    assert release.manifest["records"]["population"] == "5.000000000000"
    assert release.observations["valid_raster_cells"] == 3
    assert release.observations["zero_raster_cells"] == 1
    assert release.observations["nodata_raster_cells"] == 6


@pytest.mark.parametrize(("attributes", "error"), [
    (("road_distance_m", "routable_road_distance_m"), "road_distance_m"),
    (("routable_road_distance_m",), "routable_road_distance_m"),
    (("routing_node_distance_m",), "routing node distance"),
])
def test_matching_platform_exports_with_wrong_distances_are_rejected(dataset, attributes, error):
    for role in ("platforms", "platforms_enriched"):
        payload = parse_json(file_path(dataset, role).read_bytes())
        payload["features"][0]["properties"].update(dict.fromkeys(attributes, 12345))
        save_json(dataset, role, payload)
    with pytest.raises(ValidationError, match=f"Incorrect {error}"):
        generate_candidate(dataset, "incorrect-road-distances")


@pytest.mark.parametrize(("wkt_middle", "geojson_middle", "reversed_order", "accepted"), [
    (False, None, False, True),
    (False, 0.0002, False, False),
    (True, 0.0001, False, True),
    (True, 0.0001, True, True),
    (True, 0.0002, False, False),
    (True, None, False, False),
])
def test_complete_geometry_including_graphml_fallback(dataset, wkt_middle, geojson_middle, reversed_order, accepted):
    roads = parse_json(file_path(dataset, "roads").read_bytes())
    exported_edge = roads["features"][0]
    start, finish = exported_edge["geometry"]["coordinates"]

    def middle(offset):
        return [(start[0] + finish[0]) / 2, (start[1] + finish[1]) / 2 + offset]

    edge = tuple(exported_edge["properties"][key] for key in ("u", "v", "key"))
    if wkt_middle:
        for role in ("graph_full", "graph_routable"):
            path = file_path(dataset, role)
            graph = nx.read_graphml(path, node_type=int, force_multigraph=True)
            graph.edges[edge]["geometry"] = LineString([start, middle(0.0001), finish]).wkt
            nx.write_graphml(graph, path)
    polyline = [start, finish] if geojson_middle is None else [start, middle(geojson_middle), finish]
    exported_edge["geometry"]["coordinates"] = list(reversed(polyline)) if reversed_order else polyline
    save_json(dataset, "roads", roads)
    if accepted:
        assert generate_candidate(dataset, "matching-road-geometry").observations["full_edges"] == 2
    else:
        with pytest.raises(ValidationError, match="Road GeoJSON geometry differs"):
            generate_candidate(dataset, "changed-road-geometry")
