-- Executed as the verified database owner in a single locked transaction.
SET LOCAL createrole_self_grant = '';

CREATE ROLE wasteoptima_owner
    NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE wasteoptima_migrator
    NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE wasteoptima_app
    NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

GRANT wasteoptima_owner TO SESSION_USER WITH ADMIN FALSE, INHERIT FALSE, SET TRUE GRANTED BY SESSION_USER;
GRANT wasteoptima_owner TO wasteoptima_migrator WITH ADMIN FALSE, INHERIT FALSE, SET TRUE GRANTED BY SESSION_USER;

CREATE SCHEMA wasteoptima AUTHORIZATION wasteoptima_owner;

ALTER ROLE wasteoptima_migrator SET search_path = pg_catalog, pg_temp;
ALTER ROLE wasteoptima_app SET search_path = pg_catalog, pg_temp;

SET LOCAL ROLE wasteoptima_owner;
REVOKE ALL ON SCHEMA wasteoptima FROM PUBLIC, anon, authenticated, authenticator, service_role;
GRANT USAGE ON SCHEMA wasteoptima TO wasteoptima_app;
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
RESET ROLE;

REVOKE wasteoptima_owner FROM SESSION_USER GRANTED BY SESSION_USER RESTRICT;
