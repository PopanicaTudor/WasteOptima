"""Verify the explicit hosted privilege differences and the existing structural contract."""

import json
from pathlib import Path

from psycopg.rows import dict_row

from database.migrate import LOCK_KEY, MigrationError, _capture_application_catalog, _read_catalog_contract, _verify_catalog

from .connection import require_backend_tls


DIRECTORY = Path(__file__).resolve().parent
SECURITY = json.loads((DIRECTORY / "security_contract_pg17.json").read_text(encoding="utf-8"))
ROLES = SECURITY["roles"]
API_ROLES = SECURITY["api_roles"]


def _require(condition, message):
    if not condition:
        raise MigrationError("Hosted security contract: " + message)


def _verify_roles(connection, admin, *, staged):
    # PostgreSQL records creator grants under the bootstrap superuser (OID 10).
    attributes = connection.execute(
        """SELECT rolname, rolcanlogin, rolinherit, rolsuper, rolcreatedb,
                  rolcreaterole, rolreplication, rolbypassrls
           FROM pg_catalog.pg_roles WHERE rolname = ANY(%s) ORDER BY rolname""", (ROLES,)
    ).fetchall()
    _require(attributes == [
        (role, not staged and role != "wasteoptima_owner", False, False, False, False, False, False)
        for role in ROLES
    ], "unexpected application role attributes.")
    memberships = connection.execute(
        """SELECT parent.rolname, member.rolname, pg_catalog.pg_get_userbyid(m.grantor),
                  m.grantor = 10, m.admin_option, m.inherit_option, m.set_option
           FROM pg_catalog.pg_auth_members m
           JOIN pg_catalog.pg_roles parent ON parent.oid = m.roleid
           JOIN pg_catalog.pg_roles member ON member.oid = m.member
           WHERE parent.rolname = ANY(%s) OR member.rolname = ANY(%s)""", (ROLES, ROLES)
    ).fetchall()
    automatic = sorted(
        (role, member, automatic_grantor, can_admin, inherits, can_set)
        for role, member, _, automatic_grantor, can_admin, inherits, can_set in memberships
        if automatic_grantor
    )
    explicit = [
        (role, member, grantor, can_admin, inherits, can_set)
        for role, member, grantor, automatic_grantor, can_admin, inherits, can_set in memberships
        if not automatic_grantor
    ]
    _require(automatic == [(role, admin, True, True, False, False) for role in ROLES] and
             explicit == [("wasteoptima_owner", "wasteoptima_migrator", admin, False, False, True)],
             "unexpected membership, grantor, or role-assumption path.")


def _verify_search_paths(connection):
    logins = ["wasteoptima_app", "wasteoptima_migrator"]
    expected = "pg_catalog, pg_temp"
    settings = connection.execute(
        """SELECT r.rolname, s.setdatabase = 0, pg_catalog.substr(config.setting, length('search_path=') + 1)
           FROM pg_catalog.pg_db_role_setting s
           JOIN pg_catalog.pg_roles r ON r.oid = s.setrole
           CROSS JOIN LATERAL pg_catalog.unnest(s.setconfig) AS config(setting)
           WHERE r.rolname = ANY(%s)
             AND s.setdatabase IN (0, (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database()))
             AND pg_catalog.starts_with(config.setting, 'search_path=')
           ORDER BY r.rolname""", (logins,),
    ).fetchall()
    _require([(role, path) for role, global_setting, path in settings if global_setting]
             == [(login, expected) for login in logins],
             "unexpected persistent role search_path.")
    _require(all(path == expected for _, global_setting, path in settings if not global_setting),
             "conflicting database-specific role search_path.")


def verify_security(connection, *, admin="postgres", staged=False):
    _verify_roles(connection, admin, staged=staged)
    _verify_search_paths(connection)
    database_access = connection.execute(
        """SELECT rolname, has_database_privilege(oid, current_database(), 'CONNECT'),
                  has_database_privilege(oid, current_database(), 'CREATE'),
                  has_database_privilege(oid, current_database(), 'TEMP'),
                  has_schema_privilege(oid, 'public', 'USAGE'),
                  has_schema_privilege(oid, 'public', 'CREATE')
           FROM pg_catalog.pg_roles WHERE rolname = ANY(%s) ORDER BY rolname""", (ROLES,)
    ).fetchall()
    database = SECURITY["database_privileges"]
    public = SECURITY["public_schema_privileges"]
    _require(database_access == [(role, database["connect"], database["create"], database["temp"],
                                  public["usage"], public["create"]) for role in ROLES],
             "unexpected effective database or public-schema privileges.")
    persistent_create = connection.execute(
        """SELECT r.rolname, n.nspname FROM pg_catalog.pg_roles r
           CROSS JOIN pg_catalog.pg_namespace n
           WHERE r.rolname = ANY(%s) AND n.nspname !~ '^pg_(toast_)?temp_'
                 AND has_schema_privilege(r.oid, n.oid, 'CREATE')
           ORDER BY 1, 2""", (ROLES,)
    ).fetchall()
    _require(persistent_create == [("wasteoptima_owner", "wasteoptima")],
             "unexpected persistent CREATE privilege.")
    _require(not connection.execute(
        """SELECT EXISTS (
               SELECT FROM pg_catalog.pg_roles r
               CROSS JOIN pg_catalog.pg_namespace n JOIN pg_catalog.pg_class c ON c.relnamespace = n.oid
               WHERE r.rolname = ANY(%s) AND n.nspname = ANY(%s)
                   AND c.relkind IN ('r','p','v','m','f')
                   AND has_schema_privilege(r.oid, n.oid, 'USAGE')
                   AND (has_any_column_privilege(r.oid, c.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                        OR has_table_privilege(r.oid, c.oid, 'DELETE,TRUNCATE,TRIGGER,MAINTAIN'))
               UNION ALL
               SELECT FROM pg_catalog.pg_roles r
               CROSS JOIN pg_catalog.pg_namespace n JOIN pg_catalog.pg_proc p ON p.pronamespace = n.oid
               WHERE r.rolname = ANY(%s) AND n.nspname = ANY(%s) AND p.prosecdef
                   AND has_schema_privilege(r.oid, n.oid, 'USAGE')
                   AND has_function_privilege(r.oid, p.oid, 'EXECUTE')
           )""", (ROLES, SECURITY["protected_schemas"], ROLES, SECURITY["protected_schemas"]),
    ).fetchone()[0], "an application role has effective access to unrelated protected objects.")
    api_access = connection.execute(
        """SELECT rolname FROM pg_catalog.pg_roles
           WHERE rolname = ANY(%s) AND has_schema_privilege(oid, 'wasteoptima', 'USAGE,CREATE')""",
        (API_ROLES,),
    ).fetchall()
    _require(not api_access, "an API role has application schema access.")
    _require(not connection.execute(
        """SELECT EXISTS (
               SELECT FROM pg_catalog.pg_publication WHERE puballtables
               UNION ALL
               SELECT FROM pg_catalog.pg_publication_namespace pn JOIN pg_catalog.pg_namespace n ON n.oid = pn.pnnspid
                   WHERE n.nspname = 'wasteoptima'
               UNION ALL
               SELECT FROM pg_catalog.pg_publication_tables WHERE schemaname = 'wasteoptima'
           )"""
    ).fetchone()[0], "the application schema is covered by a publication.")


def verify_hosted_catalog(connection, actual, expected, *, admin="postgres", staged=False):
    verify_security(connection, admin=admin, staged=staged)
    replaced = set(SECURITY["environment_catalog_groups"])
    if staged:
        # The three role attributes are checked explicitly above before LOGIN provisioning.
        replaced.add("roles")
    _verify_catalog(
        actual | {"groups": {name: digest for name, digest in actual["groups"].items() if name not in replaced}},
        expected | {"groups": {name: digest for name, digest in expected["groups"].items() if name not in replaced}},
    )


def bootstrap_verified_connection(connection, *, admin="postgres"):
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
        connection.execute("SET LOCAL search_path = pg_catalog, pg_temp")
        connection.execute("SET LOCAL lock_timeout = '15s'")
        connection.execute("SET LOCAL statement_timeout = '30s'")
        require_backend_tls(connection)
        connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (LOCK_KEY,))
        _require(connection.execute(
            """SELECT session_user, current_user, rolcreaterole, rolsuper,
                      pg_catalog.pg_get_userbyid(d.datdba)
               FROM pg_catalog.pg_roles r, pg_catalog.pg_database d
               WHERE d.datname = current_database() AND r.rolname = current_user"""
        ).fetchone() == (admin, admin, True, False, admin),
            "bootstrap requires the non-superuser database owner with CREATEROLE.")
        _require(not connection.execute(
            """SELECT EXISTS (
                    SELECT FROM pg_catalog.pg_namespace WHERE nspname = 'wasteoptima'
                    UNION ALL SELECT FROM pg_catalog.pg_roles WHERE rolname = ANY(%s)
                )""", (ROLES,)
        ).fetchone()[0], "application schema or roles already exist. Inspect the target before retrying.")
        connection.execute((DIRECTORY / "bootstrap.sql").read_text(encoding="utf-8"), prepare=False)
        verify_hosted_catalog(connection, _capture_application_catalog(connection), _read_catalog_contract()["0"],
                              admin=admin, staged=True)


def verify_runtime(connection, *, admin="postgres"):
    _require(connection.execute("SELECT session_user, current_user").fetchone() ==
             ("wasteoptima_app", "wasteoptima_app"), "expected the dedicated runtime identity.")
    contract = _read_catalog_contract()
    verify_hosted_catalog(connection, _capture_application_catalog(connection), contract[max(contract, key=int)],
                          admin=admin)
    _require(connection.execute("SELECT has_schema_privilege(current_user, 'wasteoptima', 'USAGE')").fetchone()[0],
             "runtime schema USAGE is missing.")
    query = (
        """SELECT c.relname, has_table_privilege(c.oid, 'SELECT') AS read_table,
                  ARRAY(SELECT a.attname::text FROM pg_catalog.pg_attribute a
                        WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                          AND has_column_privilege(c.oid, a.attnum, 'SELECT')
                        ORDER BY a.attname) AS read_columns,
                  has_table_privilege(c.oid, 'INSERT') AS insert_table,
                  ARRAY(SELECT a.attname::text FROM pg_catalog.pg_attribute a
                        WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                          AND has_column_privilege(c.oid, a.attnum, 'INSERT')
                        ORDER BY a.attname) AS insert_columns,
                  ARRAY(SELECT a.attname::text FROM pg_catalog.pg_attribute a
                        WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                          AND has_column_privilege(c.oid, a.attnum, 'UPDATE')
                        ORDER BY a.attname) AS updated_columns,
                  has_table_privilege(c.oid, 'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                  OR has_any_column_privilege(c.oid, 'REFERENCES') AS other_access,
                  has_any_column_privilege(c.oid,
                      'SELECT WITH GRANT OPTION,INSERT WITH GRANT OPTION,UPDATE WITH GRANT OPTION') AS grant_access
           FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'wasteoptima' AND c.relkind IN ('r','p','v','m','f')
           ORDER BY c.relname"""
    )
    with connection.cursor(row_factory=dict_row) as cursor:
        access = cursor.execute(query).fetchall()
    _require(sorted(row["relname"] for row in access if row["read_table"]) == SECURITY["runtime_reads"]
             and {row["relname"]: row["read_columns"] for row in access
                  if row["read_columns"] and not row["read_table"]} == SECURITY["runtime_read_columns"]
             and sorted(row["relname"] for row in access if row["insert_table"]) == SECURITY["runtime_inserts"]
             and {row["relname"]: row["insert_columns"] for row in access
                  if row["insert_columns"] and not row["insert_table"]} == SECURITY["runtime_insert_columns"]
             and {row["relname"]: row["updated_columns"] for row in access if row["updated_columns"]}
             == SECURITY["runtime_updates"]
             and all(not row["other_access"] and not row["grant_access"] for row in access),
             "unexpected runtime table or column privileges.")
