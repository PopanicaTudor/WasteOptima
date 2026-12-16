CREATE TABLE wasteoptima.telemetry (
    message_id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES wasteoptima.simulation_run ON DELETE RESTRICT,
    entity_type text NOT NULL CHECK (entity_type IN ('container', 'vehicle')),
    entity_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence > 0),
    simulated_at timestamptz NOT NULL CHECK (isfinite(simulated_at)),
    received_at timestamptz NOT NULL DEFAULT now() CHECK (isfinite(received_at)),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    UNIQUE (run_id, entity_type, entity_id, sequence)
);

GRANT SELECT ON wasteoptima.telemetry TO wasteoptima_app;
GRANT INSERT ON wasteoptima.simulation_scenario, wasteoptima.simulation_run, wasteoptima.run_platform,
    wasteoptima.container, wasteoptima.vehicle, wasteoptima.telemetry TO wasteoptima_app;
GRANT UPDATE (volume_ml, excess_generated_ml, status, last_sequence, last_simulated_at)
    ON wasteoptima.container TO wasteoptima_app;
GRANT UPDATE (longitude, latitude, load_ml, distance_travelled_mm, status, last_sequence, last_simulated_at)
    ON wasteoptima.vehicle TO wasteoptima_app;
GRANT UPDATE (simulated_at, state_version, status, ended_at)
    ON wasteoptima.simulation_run TO wasteoptima_app;
