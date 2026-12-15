\set ON_ERROR_STOP on
\getenv nonce WASTEOPTIMA_TEST_NONCE
SELECT current_database() ~ '^wo_t09_[a-f0-9]{32}$'
    AND session_user = 'postgres' AND current_user = 'postgres'
    AND inet_server_addr() IS NULL
    AND current_setting('server_version_num')::integer / 10000 = 17 AS fixture_target \gset
\if :fixture_target
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
CREATE SCHEMA wasteoptima_fixture;
REVOKE ALL ON SCHEMA wasteoptima_fixture FROM PUBLIC;
CREATE TABLE wasteoptima_fixture.identity (nonce text PRIMARY KEY CHECK (nonce ~ '^[a-f0-9]{64}$'));
INSERT INTO wasteoptima_fixture.identity VALUES (:'nonce');
GRANT USAGE ON SCHEMA wasteoptima_fixture TO rehearsal_admin;
GRANT SELECT ON wasteoptima_fixture.identity TO rehearsal_admin;
COMMIT;
\else
DO 'BEGIN RAISE EXCEPTION ''Invalid disposable restore target''; END';
\endif
