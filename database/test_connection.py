"""Connect only to the Phase C disposable PostgreSQL fixture."""

import ipaddress
import os
import re
from contextlib import contextmanager
from hmac import compare_digest

import psycopg


class TestConnectionError(RuntimeError):
    __test__ = False


@contextmanager
def connect_fixture(login="wasteoptima_migrator", *, tls_root=None):
    passwords = {
        "postgres": "ADMIN",
        "wasteoptima_migrator": "MIGRATOR",
        "wasteoptima_app": "APP",
        "rehearsal_admin": "HOSTED_ADMIN",
    }
    prefix = "WASTEOPTIMA_TEST_"
    host = os.environ.get(prefix + "HOST", "")
    database = os.environ.get(prefix + "DATABASE", "")
    nonce = os.environ.get(prefix + "NONCE", "")
    password = os.environ.get(prefix + passwords.get(login, "") + "_PASSWORD", "")
    if any(key.upper().startswith("PG") or key.upper() == "DATABASE_URL" for key in os.environ):
        raise TestConnectionError("Ambient production or libpq configuration is prohibited.")
    if (
        login not in passwords
        or not re.fullmatch(r"wo_t09_[a-f0-9]{32}", database)
        or not re.fullmatch(r"[a-f0-9]{64}", nonce)
        or not re.fullmatch(r"[a-f0-9]{64}", password)
    ):
        raise TestConnectionError("Missing or invalid disposable PostgreSQL configuration.")
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise TestConnectionError("Expected a numeric private Docker network address.") from None
    private_networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if not any(address in ipaddress.IPv4Network(network) for network in private_networks):
        raise TestConnectionError("Fixture address is outside the private Docker address space.")

    transport = {"sslmode": "disable"}
    if tls_root is not None:
        transport = {"sslmode": "verify-full", "sslrootcert": str(tls_root)}
    with psycopg.connect(
        host=host, hostaddr=host, port=5432, dbname=database, user=login,
        password=password, connect_timeout=5, gssencmode="disable", **transport,
        options="-c search_path=pg_catalog,pg_temp", autocommit=True,
    ) as connection:
        expected = (host, host, 5432, database, login)
        info = connection.info
        if (info.host, info.hostaddr, info.port, info.dbname, info.user) != expected:
            raise TestConnectionError("Effective libpq connection parameters do not match the fixture.")
        with connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            identity = connection.execute(
                """SELECT pg_catalog.host(pg_catalog.inet_server_addr()),
                          pg_catalog.inet_server_port(), current_database(),
                          session_user, current_user, current_setting('server_version_num')::integer"""
            ).fetchone()
            if identity[:5] != (host, 5432, database, login, login) or identity[5] // 10000 != 17:
                raise TestConnectionError("Unexpected disposable PostgreSQL server or login.")
            try:
                rows = connection.execute("SELECT nonce FROM wasteoptima_fixture.identity").fetchall()
            except psycopg.Error:
                raise TestConnectionError("Disposable server identity is unavailable.") from None
            if len(rows) != 1 or not compare_digest(rows[0][0], nonce):
                raise TestConnectionError("Disposable server identity does not match.")
        yield connection
