\set ON_ERROR_STOP on
\getenv nonce WASTEOPTIMA_TEST_NONCE
\getenv rehearsal_password WASTEOPTIMA_TEST_HOSTED_ADMIN_PASSWORD
SELECT current_database() ~ '^wo_t09_[a-f0-9]{32}$'
    AND session_user = 'postgres' AND current_user = 'postgres'
    AND inet_server_addr() IS NULL
    AND current_setting('server_version_num')::integer / 10000 = 17 AS fixture_target \gset
\if :fixture_target
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
CREATE ROLE rehearsal_admin LOGIN NOINHERIT NOSUPERUSER CREATEROLE PASSWORD :'rehearsal_password';
SELECT format('ALTER DATABASE %I OWNER TO rehearsal_admin', current_database()) \gexec
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE authenticator NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE SCHEMA managed_rehearsal;
CREATE TABLE managed_rehearsal.example (id integer);
CREATE SCHEMA auth;
CREATE TABLE auth.synthetic_private (id integer);
GRANT USAGE ON SCHEMA managed_rehearsal TO anon;
GRANT SELECT ON managed_rehearsal.example TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO authenticated;
CREATE PUBLICATION supabase_realtime;
CREATE SCHEMA wasteoptima_fixture;
REVOKE ALL ON SCHEMA wasteoptima_fixture FROM PUBLIC;
CREATE TABLE wasteoptima_fixture.identity (nonce text PRIMARY KEY CHECK (nonce ~ '^[a-f0-9]{64}$'));
INSERT INTO wasteoptima_fixture.identity VALUES (:'nonce');
GRANT USAGE ON SCHEMA wasteoptima_fixture TO rehearsal_admin;
GRANT SELECT ON wasteoptima_fixture.identity TO rehearsal_admin;
COMMIT;
\else
DO 'BEGIN RAISE EXCEPTION ''Invalid disposable bootstrap target''; END';
\endif
