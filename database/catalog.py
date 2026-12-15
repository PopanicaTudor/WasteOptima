"""Stable PostgreSQL 17 catalog fingerprints for the private application schema."""

import hashlib
import json


# Names and deparsed definitions avoid cluster-assigned OIDs and physical statistics.
CATALOG = {
    "schema": """
        SELECT nspname, pg_get_userbyid(nspowner), nspacl::text
        FROM pg_namespace WHERE nspname = 'wasteoptima'
    """,
    "roles": """
        SELECT rolname, rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
        FROM pg_roles WHERE rolname IN ('wasteoptima_owner', 'wasteoptima_migrator', 'wasteoptima_app')
    """,
    "membership": """
        SELECT parent.rolname, member.rolname, admin_option, inherit_option, set_option
        FROM pg_auth_members membership
        JOIN pg_roles parent ON parent.oid = membership.roleid
        JOIN pg_roles member ON member.oid = membership.member
        WHERE parent.rolname IN ('wasteoptima_owner', 'wasteoptima_migrator', 'wasteoptima_app')
           OR member.rolname IN ('wasteoptima_owner', 'wasteoptima_migrator', 'wasteoptima_app')
    """,
    "database_access": """
        SELECT rolname, has_database_privilege(oid, current_database(), 'CONNECT'),
               has_database_privilege(oid, current_database(), 'CREATE'),
               has_database_privilege(oid, current_database(), 'TEMP'),
               has_schema_privilege(oid, 'public', 'CREATE')
        FROM pg_roles WHERE rolname IN ('wasteoptima_owner', 'wasteoptima_migrator', 'wasteoptima_app')
    """,
    "default_grants": """
        SELECT pg_get_userbyid(defaclrole), coalesce(nspname, ''), defaclobjtype, defaclacl::text
        FROM pg_default_acl LEFT JOIN pg_namespace ON pg_namespace.oid = defaclnamespace
        WHERE pg_get_userbyid(defaclrole) = 'wasteoptima_owner' OR nspname = 'wasteoptima'
    """,
    "namespace_objects": """
        SELECT pg_describe_object(d.classid, d.objid, d.objsubid)
        FROM pg_depend d JOIN pg_namespace n ON n.oid = d.refobjid
        WHERE d.refclassid = 'pg_namespace'::regclass AND n.nspname = 'wasteoptima'
    """,
    "table:relations": """
        SELECT c.relname, c.relname, c.relkind, pg_get_userbyid(c.relowner), c.relpersistence,
               c.relacl::text, c.relrowsecurity, c.relforcerowsecurity, c.relispartition,
               c.reloptions, c.relreplident
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'wasteoptima' AND c.relkind NOT IN ('i', 'I')
    """,
    "table:columns": """
        SELECT c.relname, row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum),
               a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               pg_get_expr(d.adbin, d.adrelid), a.attidentity, a.attgenerated, a.attacl::text,
               cn.nspname, coll.collname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON c.oid = a.attrelid
        LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        LEFT JOIN pg_collation coll ON coll.oid = a.attcollation
        LEFT JOIN pg_namespace cn ON cn.oid = coll.collnamespace
        WHERE n.nspname = 'wasteoptima' AND c.relkind NOT IN ('i', 'I')
          AND a.attnum > 0 AND NOT a.attisdropped
    """,
    "table:constraints": """
        SELECT c.relname, k.conname, pg_get_constraintdef(k.oid),
               k.convalidated, k.condeferrable, k.condeferred, k.connoinherit
        FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
        JOIN pg_namespace n ON n.oid = k.connamespace WHERE n.nspname = 'wasteoptima'
    """,
    "table:indexes": """
        SELECT c.relname, i.relname, pg_get_indexdef(i.oid),
               ix.indisvalid, ix.indisready, ix.indislive, pg_get_userbyid(i.relowner)
        FROM pg_index ix JOIN pg_class i ON i.oid = ix.indexrelid
        JOIN pg_class c ON c.oid = ix.indrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'wasteoptima'
    """,
    "table:permissions": """
        SELECT c.relname, r.rolname, p.privilege, has_table_privilege(r.oid, c.oid, p.privilege)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        CROSS JOIN pg_roles r
        CROSS JOIN (VALUES ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'),
                           ('REFERENCES'), ('TRIGGER'), ('MAINTAIN')) p(privilege)
        WHERE n.nspname = 'wasteoptima' AND c.relkind IN ('r', 'p')
          AND r.rolname IN ('wasteoptima_app', 'wasteoptima_migrator')
    """,
    "table:user_triggers": """
        SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid), t.tgenabled
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'wasteoptima' AND NOT t.tgisinternal
    """,
    "table:internal_triggers": """
        SELECT c.relname, pn.nspname, p.proname, t.tgtype, t.tgenabled,
               k.conname, owner_table.relname, owner_ns.nspname
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_proc p ON p.oid = t.tgfoid JOIN pg_namespace pn ON pn.oid = p.pronamespace
        LEFT JOIN pg_constraint k ON k.oid = t.tgconstraint
        LEFT JOIN pg_class owner_table ON owner_table.oid = k.conrelid
        LEFT JOIN pg_namespace owner_ns ON owner_ns.oid = owner_table.relnamespace
        WHERE n.nspname = 'wasteoptima' AND t.tgisinternal
    """,
    "table:rules": """
        SELECT c.relname, r.rulename, pg_get_ruledef(r.oid), r.ev_enabled
        FROM pg_rewrite r JOIN pg_class c ON c.oid = r.ev_class
        JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'wasteoptima'
    """,
    "table:policies": """
        SELECT tablename, policyname, permissive, roles, cmd, qual, with_check
        FROM pg_policies WHERE schemaname = 'wasteoptima'
    """,
    "table:publications": """
        SELECT tablename, pubname, attnames, rowfilter
        FROM pg_publication_tables WHERE schemaname = 'wasteoptima'
    """,
}


def has_application_inheritance(connection):
    """Include partition links and inheritance crossing the schema boundary."""
    return connection.execute(
        """SELECT EXISTS (
               SELECT 1
               FROM pg_catalog.pg_inherits AS inheritance
               JOIN pg_catalog.pg_class AS parent ON parent.oid = inheritance.inhparent
               JOIN pg_catalog.pg_class AS child ON child.oid = inheritance.inhrelid
               JOIN pg_catalog.pg_namespace AS parent_ns ON parent_ns.oid = parent.relnamespace
               JOIN pg_catalog.pg_namespace AS child_ns ON child_ns.oid = child.relnamespace
               WHERE parent_ns.nspname = 'wasteoptima' OR child_ns.nspname = 'wasteoptima'
           )"""
    ).fetchone()[0]


def _fingerprint(rows):
    encoded = sorted(json.dumps(row, ensure_ascii=True) for row in rows)
    return hashlib.sha256("\n".join(encoded).encode("ascii")).hexdigest()


def capture_catalog(connection):
    groups = {}
    per_table = {}
    for name, query in CATALOG.items():
        rows = connection.execute(query).fetchall()
        if not name.startswith("table:"):
            groups[name] = _fingerprint(rows)
            continue
        for table_name, *row in rows:
            per_table.setdefault(table_name, []).append((name, row))
    return {"groups": groups, "objects": {name: _fingerprint(rows) for name, rows in sorted(per_table.items())}}
