CREATE TABLE wasteoptima.collection_request (
    run_id uuid NOT NULL,
    request_id uuid NOT NULL,
    container_id uuid NOT NULL,
    fraction_code text NOT NULL,
    request_type text NOT NULL CHECK (request_type IN ('scheduled', 'threshold', 'preventive')),
    priority smallint NOT NULL CHECK (priority >= 0),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'assigned', 'in_progress', 'fulfilled', 'cancelled')),
    created_sim_at timestamptz NOT NULL CHECK (isfinite(created_sim_at)),
    updated_sim_at timestamptz NOT NULL CHECK (isfinite(updated_sim_at) AND updated_sim_at >= created_sim_at),
    closed_sim_at timestamptz CHECK (isfinite(closed_sim_at) AND closed_sim_at BETWEEN created_sim_at AND updated_sim_at),
    PRIMARY KEY (run_id, request_id),
    UNIQUE (run_id, request_id, fraction_code),
    FOREIGN KEY (run_id, container_id, fraction_code) REFERENCES wasteoptima.container (run_id, container_id, fraction_code)
        ON DELETE RESTRICT,
    CONSTRAINT collection_request_closed CHECK ((status IN ('fulfilled', 'cancelled')) = (closed_sim_at IS NOT NULL))
);

CREATE UNIQUE INDEX collection_request_one_active ON wasteoptima.collection_request (run_id, container_id)
    WHERE status IN ('pending', 'assigned', 'in_progress');
CREATE INDEX collection_request_pending_queue
    ON wasteoptima.collection_request (run_id, priority DESC, created_sim_at, request_id) WHERE status = 'pending';

CREATE TABLE wasteoptima.route (
    run_id uuid NOT NULL,
    route_id uuid NOT NULL,
    vehicle_id uuid NOT NULL,
    fraction_code text NOT NULL,
    replaces_route_id uuid CHECK (replaces_route_id <> route_id),
    geometry jsonb NOT NULL,
    planned_distance_m double precision NOT NULL CHECK (planned_distance_m >= 0 AND planned_distance_m < 'Infinity'),
    status text NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'active', 'completed', 'superseded', 'cancelled', 'failed')),
    created_sim_at timestamptz NOT NULL CHECK (isfinite(created_sim_at)),
    activated_sim_at timestamptz CHECK (isfinite(activated_sim_at) AND activated_sim_at >= created_sim_at),
    closed_sim_at timestamptz CHECK (
        isfinite(closed_sim_at) AND closed_sim_at >= coalesce(activated_sim_at, created_sim_at)
    ),
    PRIMARY KEY (run_id, route_id),
    UNIQUE (run_id, route_id, fraction_code),
    FOREIGN KEY (run_id, vehicle_id, fraction_code) REFERENCES wasteoptima.vehicle (run_id, vehicle_id, fraction_code)
        ON DELETE RESTRICT,
    FOREIGN KEY (run_id, replaces_route_id, fraction_code)
        REFERENCES wasteoptima.route (run_id, route_id, fraction_code) MATCH SIMPLE ON DELETE RESTRICT,
    CONSTRAINT route_lifecycle CHECK (
        (status <> 'planned' OR activated_sim_at IS NULL)
        AND (status NOT IN ('active', 'completed') OR activated_sim_at IS NOT NULL)
        AND (status IN ('completed', 'superseded', 'cancelled', 'failed')) = (closed_sim_at IS NOT NULL)
    ),
    CONSTRAINT route_geometry CHECK ((CASE
        WHEN jsonb_typeof(geometry) = 'object' AND geometry->>'type' = 'LineString'
            AND jsonb_typeof(geometry->'coordinates') = 'array'
        THEN jsonb_array_length(geometry->'coordinates') >= 2 AND NOT jsonb_path_exists(
            geometry->'coordinates',
            'strict $[*] ? (@.type() != "array" || @.size() != 2
                || @[0].type() != "number" || @[1].type() != "number")'
        )
        ELSE false
    END) IS TRUE)
);

CREATE UNIQUE INDEX route_one_active ON wasteoptima.route (run_id, vehicle_id) WHERE status = 'active';
CREATE INDEX route_vehicle_history ON wasteoptima.route (run_id, vehicle_id, created_sim_at DESC);

CREATE TABLE wasteoptima.route_stop (
    run_id uuid NOT NULL,
    route_id uuid NOT NULL,
    stop_no integer NOT NULL CHECK (stop_no > 0),
    fraction_code text NOT NULL,
    request_id uuid,
    disposal_point_id uuid,
    planned_sim_at timestamptz CHECK (isfinite(planned_sim_at)),
    status text NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'in_progress', 'done', 'skipped', 'failed', 'superseded')),
    PRIMARY KEY (run_id, route_id, stop_no),
    FOREIGN KEY (run_id, route_id, fraction_code) REFERENCES wasteoptima.route (run_id, route_id, fraction_code)
        ON DELETE RESTRICT,
    FOREIGN KEY (run_id, request_id, fraction_code)
        REFERENCES wasteoptima.collection_request (run_id, request_id, fraction_code) MATCH SIMPLE ON DELETE RESTRICT,
    FOREIGN KEY (run_id, disposal_point_id) REFERENCES wasteoptima.disposal_point MATCH SIMPLE ON DELETE RESTRICT,
    CONSTRAINT route_stop_exact_target CHECK (num_nonnulls(request_id, disposal_point_id) = 1)
);

CREATE UNIQUE INDEX route_stop_one_live_reservation ON wasteoptima.route_stop (run_id, request_id)
    WHERE request_id IS NOT NULL AND status IN ('planned', 'in_progress');

CREATE TABLE wasteoptima.collection_operation (
    run_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    route_id uuid NOT NULL,
    stop_no integer NOT NULL,
    attempt_no integer NOT NULL CHECK (attempt_no > 0),
    command_id uuid NOT NULL,
    confirmation_message_id uuid,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'sent', 'executing', 'succeeded', 'failed', 'cancelled')),
    actual_volume_ml bigint CHECK (actual_volume_ml >= 0),
    started_sim_at timestamptz CHECK (isfinite(started_sim_at)),
    finished_sim_at timestamptz CHECK (
        isfinite(finished_sim_at) AND (started_sim_at IS NULL OR finished_sim_at >= started_sim_at)
    ),
    recorded_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(recorded_at)),
    failure_code text CHECK (btrim(failure_code) <> ''),
    incident_details jsonb CHECK (jsonb_typeof(incident_details) = 'object'),
    PRIMARY KEY (run_id, operation_id),
    UNIQUE (run_id, route_id, stop_no, attempt_no),
    UNIQUE (run_id, command_id),
    UNIQUE (run_id, confirmation_message_id),
    FOREIGN KEY (run_id, route_id, stop_no) REFERENCES wasteoptima.route_stop ON DELETE RESTRICT,
    CONSTRAINT collection_operation_outcome CHECK (
        CASE status
            WHEN 'succeeded' THEN actual_volume_ml IS NOT NULL AND started_sim_at IS NOT NULL
                AND finished_sim_at IS NOT NULL AND failure_code IS NULL
            WHEN 'failed' THEN actual_volume_ml IS NULL AND failure_code IS NOT NULL AND finished_sim_at IS NOT NULL
            WHEN 'cancelled' THEN actual_volume_ml IS NULL AND finished_sim_at IS NOT NULL
            WHEN 'executing' THEN actual_volume_ml IS NULL AND started_sim_at IS NOT NULL
                AND finished_sim_at IS NULL AND failure_code IS NULL AND confirmation_message_id IS NULL
            ELSE actual_volume_ml IS NULL AND started_sim_at IS NULL
                AND finished_sim_at IS NULL AND failure_code IS NULL AND confirmation_message_id IS NULL
        END
    )
);

CREATE UNIQUE INDEX collection_operation_one_open ON wasteoptima.collection_operation (run_id, route_id, stop_no)
    WHERE status IN ('pending', 'sent', 'executing');
CREATE UNIQUE INDEX collection_operation_one_success ON wasteoptima.collection_operation (run_id, route_id, stop_no)
    WHERE status = 'succeeded';
CREATE INDEX collection_operation_finished_history ON wasteoptima.collection_operation (run_id, finished_sim_at DESC)
    WHERE finished_sim_at IS NOT NULL;
