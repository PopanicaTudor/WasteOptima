-- Executed solely through docker exec on the recorded disposable server.
\set ON_ERROR_STOP on
\getenv fixture_nonce WASTEOPTIMA_TEST_NONCE
\getenv migrator_password WASTEOPTIMA_TEST_MIGRATOR_PASSWORD
\getenv app_password WASTEOPTIMA_TEST_APP_PASSWORD
SELECT current_database() ~ '^wo_t09_[a-f0-9]{32}$'
    AND session_user = 'postgres' AND current_user = 'postgres'
    AND inet_server_addr() IS NULL
    AND current_setting('server_version_num')::integer / 10000 = 17 AS fixture_target \gset
\if :fixture_target
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
CREATE ROLE wasteoptima_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE wasteoptima_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'migrator_password';
CREATE ROLE wasteoptima_app LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'app_password';
GRANT wasteoptima_owner TO wasteoptima_migrator WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO wasteoptima_migrator, wasteoptima_app', current_database()) \gexec
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA wasteoptima AUTHORIZATION wasteoptima_owner;
REVOKE ALL ON SCHEMA wasteoptima FROM PUBLIC;
GRANT USAGE ON SCHEMA wasteoptima TO wasteoptima_app;
ALTER DEFAULT PRIVILEGES FOR ROLE wasteoptima_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
CREATE SCHEMA wasteoptima_fixture;
REVOKE ALL ON SCHEMA wasteoptima_fixture FROM PUBLIC;
CREATE TABLE wasteoptima_fixture.identity (nonce text PRIMARY KEY CHECK (nonce ~ '^[a-f0-9]{64}$'));
INSERT INTO wasteoptima_fixture.identity VALUES (:'fixture_nonce');
GRANT USAGE ON SCHEMA wasteoptima_fixture TO wasteoptima_migrator, wasteoptima_app;
GRANT SELECT ON wasteoptima_fixture.identity TO wasteoptima_migrator, wasteoptima_app;
COMMIT;
\else
DO 'BEGIN RAISE EXCEPTION ''Invalid disposable bootstrap target''; END';
\endif
