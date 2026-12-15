CREATE TABLE wasteoptima.gis_dataset_version (
    gis_dataset_id uuid PRIMARY KEY,
    version_label text NOT NULL UNIQUE CHECK (btrim(version_label) <> ''),
    manifest_version smallint NOT NULL CHECK (manifest_version > 0),
    fingerprint bytea NOT NULL UNIQUE CHECK (octet_length(fingerprint) = 32),
    source_metadata jsonb NOT NULL CHECK (jsonb_typeof(source_metadata) = 'object'),
    imported_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(imported_at))
);

CREATE TABLE wasteoptima.gis_artifact (
    gis_dataset_id uuid NOT NULL REFERENCES wasteoptima.gis_dataset_version ON DELETE RESTRICT,
    artifact_kind text NOT NULL CHECK (btrim(artifact_kind) <> ''),
    relative_path text NOT NULL CHECK (
        btrim(relative_path) <> '' AND relative_path !~ '(^/|(^|/)\.{1,2}(/|$)|:)'
        AND strpos(relative_path, chr(92)) = 0
    ),
    format text NOT NULL CHECK (btrim(format) <> ''),
    crs text CHECK (btrim(crs) <> ''),
    byte_size bigint NOT NULL CHECK (byte_size > 0),
    sha256 bytea NOT NULL CHECK (octet_length(sha256) = 32),
    metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(metadata) = 'object'),
    PRIMARY KEY (gis_dataset_id, artifact_kind)
);

CREATE TABLE wasteoptima.collection_platform (
    gis_dataset_id uuid NOT NULL REFERENCES wasteoptima.gis_dataset_version ON DELETE RESTRICT,
    source_platform_id integer NOT NULL CHECK (source_platform_id > 0),
    name text NOT NULL,
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    nearest_node bigint NOT NULL CHECK (nearest_node > 0),
    routing_node bigint NOT NULL CHECK (routing_node > 0),
    nearest_node_in_scc boolean NOT NULL,
    road_distance_m double precision NOT NULL CHECK (road_distance_m >= 0 AND road_distance_m < 'Infinity'),
    routable_road_distance_m double precision NOT NULL
        CHECK (routable_road_distance_m >= 0 AND routable_road_distance_m < 'Infinity'),
    routing_node_distance_m double precision NOT NULL CHECK (routing_node_distance_m >= 0 AND routing_node_distance_m < 'Infinity'),
    PRIMARY KEY (gis_dataset_id, source_platform_id)
);

CREATE TABLE wasteoptima.population_cell (
    gis_dataset_id uuid NOT NULL REFERENCES wasteoptima.gis_dataset_version ON DELETE RESTRICT,
    population_cell_id bigint NOT NULL CHECK (population_cell_id > 0),
    source_row integer NOT NULL CHECK (source_row >= 0),
    source_col integer NOT NULL CHECK (source_col >= 0),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    estimated_population numeric(20,12) NOT NULL CHECK (estimated_population > 0 AND estimated_population <> 'NaN'),
    baseline_platform_id integer,
    baseline_distance_m double precision CHECK (baseline_distance_m >= 0 AND baseline_distance_m < 'Infinity'),
    PRIMARY KEY (gis_dataset_id, population_cell_id),
    UNIQUE (gis_dataset_id, source_row, source_col),
    FOREIGN KEY (gis_dataset_id, baseline_platform_id)
        REFERENCES wasteoptima.collection_platform MATCH SIMPLE ON DELETE RESTRICT,
    CONSTRAINT population_cell_baseline_pair CHECK ((baseline_platform_id IS NULL) = (baseline_distance_m IS NULL))
);

GRANT SELECT ON wasteoptima.gis_dataset_version, wasteoptima.gis_artifact,
    wasteoptima.collection_platform, wasteoptima.population_cell TO wasteoptima_app;
