CREATE TABLE wasteoptima.simulation_scenario (
    scenario_id uuid PRIMARY KEY,
    gis_dataset_id uuid NOT NULL REFERENCES wasteoptima.gis_dataset_version ON DELETE RESTRICT,
    name text NOT NULL CHECK (btrim(name) <> ''),
    config_schema_version smallint NOT NULL DEFAULT 1 CHECK (config_schema_version > 0),
    configuration jsonb NOT NULL CHECK (jsonb_typeof(configuration) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(created_at)),
    archived_at timestamptz CHECK (isfinite(archived_at) AND archived_at >= created_at),
    UNIQUE (scenario_id, gis_dataset_id)
);

CREATE TABLE wasteoptima.simulation_run (
    run_id uuid PRIMARY KEY,
    scenario_id uuid NOT NULL,
    gis_dataset_id uuid NOT NULL,
    strategy text NOT NULL CHECK (strategy IN ('traditional', 'optimized')),
    seed bigint NOT NULL,
    sim_start_at timestamptz NOT NULL CHECK (isfinite(sim_start_at)),
    simulated_at timestamptz NOT NULL CHECK (isfinite(simulated_at)),
    horizon_ms bigint NOT NULL CHECK (horizon_ms > 0),
    telemetry_interval_ms integer NOT NULL DEFAULT 5000 CHECK (telemetry_interval_ms > 0),
    threshold_basis_points smallint NOT NULL DEFAULT 8000 CHECK (threshold_basis_points BETWEEN 1 AND 10000),
    snapshot_schema_version smallint NOT NULL DEFAULT 1 CHECK (snapshot_schema_version > 0),
    config_snapshot jsonb NOT NULL CHECK (jsonb_typeof(config_snapshot) = 'object'),
    algorithm_versions jsonb NOT NULL CHECK (jsonb_typeof(algorithm_versions) = 'object'),
    input_fingerprint bytea CHECK (octet_length(input_fingerprint) = 32),
    generation_digest bytea CHECK (octet_length(generation_digest) = 32),
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'initialized', 'running', 'paused', 'completed', 'stopped', 'failed')),
    draft_revision bigint NOT NULL DEFAULT 0 CHECK (draft_revision >= 0),
    state_version bigint NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    created_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(created_at)),
    initialized_at timestamptz CHECK (isfinite(initialized_at) AND initialized_at >= created_at),
    ended_at timestamptz CHECK (isfinite(ended_at)),
    UNIQUE (run_id, gis_dataset_id),
    FOREIGN KEY (scenario_id, gis_dataset_id) REFERENCES wasteoptima.simulation_scenario (scenario_id, gis_dataset_id)
        ON DELETE RESTRICT,
    CONSTRAINT simulation_run_seal CHECK (
        (status = 'draft') = (initialized_at IS NULL)
        AND (status = 'draft') = (input_fingerprint IS NULL)
        AND (status IN ('completed', 'stopped', 'failed')) = (ended_at IS NOT NULL)
        AND (ended_at IS NULL OR (ended_at >= initialized_at) IS TRUE)
        AND (status NOT IN ('draft', 'initialized') OR generation_digest IS NULL)
    ),
    CONSTRAINT simulation_run_clock CHECK (
        simulated_at >= sim_start_at
        AND (extract(epoch FROM simulated_at) - extract(epoch FROM sim_start_at)) * 1000 <= horizon_ms
        AND (status NOT IN ('draft', 'initialized') OR simulated_at = sim_start_at)
        AND (status <> 'completed'
            OR (extract(epoch FROM simulated_at) - extract(epoch FROM sim_start_at)) * 1000 = horizon_ms)
    )
);

CREATE INDEX simulation_run_scenario_history ON wasteoptima.simulation_run (scenario_id, created_at DESC);

CREATE TABLE wasteoptima.run_platform (
    run_id uuid NOT NULL,
    run_platform_id uuid NOT NULL,
    gis_dataset_id uuid NOT NULL,
    reference_platform_id integer,
    logical_key text NOT NULL CHECK (btrim(logical_key) <> ''),
    label text,
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    routing_node bigint CHECK (routing_node > 0),
    is_active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (run_id, run_platform_id),
    UNIQUE (run_id, logical_key),
    UNIQUE (run_id, reference_platform_id),
    UNIQUE (run_id, run_platform_id, is_active),
    FOREIGN KEY (run_id, gis_dataset_id) REFERENCES wasteoptima.simulation_run (run_id, gis_dataset_id) ON DELETE RESTRICT,
    FOREIGN KEY (gis_dataset_id, reference_platform_id)
        REFERENCES wasteoptima.collection_platform MATCH SIMPLE ON DELETE RESTRICT
);

CREATE TABLE wasteoptima.population_assignment (
    run_id uuid NOT NULL,
    population_cell_id bigint NOT NULL,
    gis_dataset_id uuid NOT NULL,
    run_platform_id uuid NOT NULL,
    platform_active boolean NOT NULL DEFAULT true CHECK (platform_active),
    distance_m double precision NOT NULL CHECK (distance_m >= 0 AND distance_m < 'Infinity'),
    PRIMARY KEY (run_id, population_cell_id),
    FOREIGN KEY (run_id, gis_dataset_id) REFERENCES wasteoptima.simulation_run (run_id, gis_dataset_id) ON DELETE RESTRICT,
    FOREIGN KEY (gis_dataset_id, population_cell_id) REFERENCES wasteoptima.population_cell ON DELETE RESTRICT,
    FOREIGN KEY (run_id, run_platform_id, platform_active)
        REFERENCES wasteoptima.run_platform (run_id, run_platform_id, is_active) ON DELETE RESTRICT
);

CREATE INDEX population_assignment_platform ON wasteoptima.population_assignment (run_id, run_platform_id);

CREATE TABLE wasteoptima.waste_fraction (
    fraction_code text PRIMARY KEY CHECK (fraction_code IN ('PLASTIC_METAL', 'PAPER_CARDBOARD', 'BIODEGRADABLE', 'RESIDUAL')),
    display_name text NOT NULL CHECK (btrim(display_name) <> '')
);

INSERT INTO wasteoptima.waste_fraction (fraction_code, display_name) VALUES
    ('PLASTIC_METAL', 'Plastic și metal'),
    ('PAPER_CARDBOARD', 'Hârtie și carton'),
    ('BIODEGRADABLE', 'Biodegradabil'),
    ('RESIDUAL', 'Rezidual');

GRANT SELECT ON wasteoptima.waste_fraction TO wasteoptima_app;

CREATE TABLE wasteoptima.container (
    run_id uuid NOT NULL,
    container_id uuid NOT NULL,
    run_platform_id uuid NOT NULL,
    platform_active boolean NOT NULL DEFAULT true CHECK (platform_active),
    fraction_code text NOT NULL REFERENCES wasteoptima.waste_fraction ON DELETE RESTRICT,
    capacity_ml bigint NOT NULL CHECK (capacity_ml > 0),
    initial_volume_ml bigint NOT NULL CHECK (initial_volume_ml BETWEEN 0 AND capacity_ml),
    volume_ml bigint NOT NULL CHECK (volume_ml BETWEEN 0 AND capacity_ml),
    excess_generated_ml bigint NOT NULL DEFAULT 0 CHECK (excess_generated_ml >= 0),
    status text NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'out_of_service')),
    last_sequence bigint CHECK (last_sequence > 0),
    last_simulated_at timestamptz CHECK (isfinite(last_simulated_at)),
    PRIMARY KEY (run_id, container_id),
    UNIQUE (run_id, run_platform_id, fraction_code),
    UNIQUE (run_id, container_id, fraction_code),
    FOREIGN KEY (run_id, run_platform_id, platform_active)
        REFERENCES wasteoptima.run_platform (run_id, run_platform_id, is_active) ON DELETE RESTRICT,
    CONSTRAINT container_cursor_pair CHECK ((last_sequence IS NULL) = (last_simulated_at IS NULL))
);

CREATE TABLE wasteoptima.vehicle (
    run_id uuid NOT NULL REFERENCES wasteoptima.simulation_run ON DELETE RESTRICT,
    vehicle_id uuid NOT NULL,
    logical_key text NOT NULL CHECK (btrim(logical_key) <> ''),
    fraction_code text NOT NULL REFERENCES wasteoptima.waste_fraction ON DELETE RESTRICT,
    capacity_ml bigint NOT NULL CHECK (capacity_ml > 0),
    initial_load_ml bigint NOT NULL CHECK (initial_load_ml BETWEEN 0 AND capacity_ml),
    load_ml bigint NOT NULL CHECK (load_ml BETWEEN 0 AND capacity_ml),
    initial_node bigint NOT NULL CHECK (initial_node > 0),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    distance_travelled_mm bigint NOT NULL DEFAULT 0 CHECK (distance_travelled_mm >= 0),
    status text NOT NULL DEFAULT 'idle' CHECK (status IN ('idle', 'travelling', 'collecting', 'unloading', 'unavailable')),
    last_sequence bigint CHECK (last_sequence > 0),
    last_simulated_at timestamptz CHECK (isfinite(last_simulated_at)),
    PRIMARY KEY (run_id, vehicle_id),
    UNIQUE (run_id, logical_key),
    UNIQUE (run_id, vehicle_id, fraction_code),
    CONSTRAINT vehicle_cursor_pair CHECK ((last_sequence IS NULL) = (last_simulated_at IS NULL))
);

CREATE TABLE wasteoptima.disposal_point (
    run_id uuid NOT NULL REFERENCES wasteoptima.simulation_run ON DELETE RESTRICT,
    disposal_point_id uuid NOT NULL,
    logical_key text NOT NULL CHECK (btrim(logical_key) <> ''),
    name text NOT NULL CHECK (btrim(name) <> ''),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    routing_node bigint NOT NULL CHECK (routing_node > 0),
    PRIMARY KEY (run_id, disposal_point_id),
    UNIQUE (run_id, logical_key)
);
