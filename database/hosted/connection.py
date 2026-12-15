"""Authorize the named Supabase Session pooler before handing a connection to a command."""

import hashlib
import json
import os
import re
import socket
import ssl
import time
from contextlib import contextmanager
from dataclasses import dataclass
from hmac import compare_digest
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg


class TargetError(RuntimeError):
    pass


LOGINS = {
    "inspect": "postgres",
    "bootstrap": "postgres",
    "status": "wasteoptima_migrator",
    "migrate": "wasteoptima_migrator",
    "publish": "wasteoptima_migrator",
    "runtime-check": "wasteoptima_app",
}
WRITES = frozenset({"bootstrap", "migrate", "publish"})
REVIEWED_CA_SHA256 = "807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa"


@dataclass(frozen=True)
class HostedTarget:
    project_ref: str
    host: str
    port: int
    database: str
    login: str
    ca_file: Path
    ca_sha256: str

    @property
    def pooler_login(self):
        return f"{self.login}.{self.project_ref}"


def load_target(path, action):
    try:
        # The target file records independently reviewed Dashboard values, never credentials.
        with path.open(encoding="utf-8-sig") as file:
            config = json.load(file, object_pairs_hook=_unique_fields)
        required = {"project_ref", "host", "port", "database", "login", "ca_file", "ca_sha256"}
        if not isinstance(config, dict) or set(config) != required:
            raise TargetError("Target fields must match the documented hosted configuration.")
        target = HostedTarget(**(config | {"ca_file": Path(config["ca_file"])}))
    except (OSError, ValueError, TypeError) as error:
        raise TargetError("Missing or invalid hosted target configuration.") from None
    _validate_target(target, action)
    return target


def _validate_target(target, action):
    if not isinstance(target.project_ref, str) or not re.fullmatch(r"[a-z0-9]{20}", target.project_ref):
        raise TargetError("Expected the independently recorded Supabase project reference.")
    if not isinstance(target.host, str) or not re.fullmatch(r"aws-[0-9]+-eu-central-1\.pooler\.supabase\.com", target.host):
        raise TargetError("Expected one exact Frankfurt Shared Session pooler hostname.")
    if type(target.port) is not int or target.port != 5432 or target.database != "postgres":
        raise TargetError("Expected the Session pooler port and the reviewed postgres database.")
    if target.login != LOGINS[action]:
        raise TargetError("The target login does not match the selected operation.")
    if not target.ca_file.is_absolute() or not isinstance(target.ca_sha256, str) or target.ca_sha256.lower() != REVIEWED_CA_SHA256:
        raise TargetError("Supply an absolute CA path and the approved X.509 SHA-256.")


def _unique_fields(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise TargetError("The hosted target contains duplicate fields.")
        values[key] = value
    return values


def authorize(action, target, *, confirmation=None, approved_operation=None, fingerprint=None, approved_release=None):
    if action in WRITES and (confirmation != target.project_ref or approved_operation != action):
        raise TargetError("Explicit approval of the operation and exact project reference is required.")
    if action == "publish" and (
        not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
        or fingerprint != approved_release
    ):
        raise TargetError("Separate publication approval must match the exact GIS release fingerprint.")


def certificate_bytes(path, expected_fingerprint):
    try:
        pem = path.read_bytes()
        text = pem.decode("ascii")
        if not re.fullmatch(r"\s*-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*", text):
            raise TargetError("Expected exactly one PEM CA certificate.")
        der = ssl.PEM_cert_to_DER_cert(text.strip())
        if not compare_digest(hashlib.sha256(der).hexdigest(), expected_fingerprint.lower()):
            raise TargetError("CA X.509 SHA-256 does not match the reviewed fingerprint.")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=text)
        certificates = context.get_ca_certs()
        if len(certificates) != 1:
            raise TargetError("The reviewed certificate must be a CA.")
        certificate = certificates[0]
        if not ssl.cert_time_to_seconds(certificate["notBefore"]) <= time.time() <= ssl.cert_time_to_seconds(certificate["notAfter"]):
            raise TargetError("The reviewed CA is outside its validity period.")
    except (OSError, ValueError, UnicodeError):
        raise TargetError("The reviewed CA could not be read or decoded.") from None
    return pem


def reject_ambient_settings():
    if any(key.upper().startswith("PG")
           or key.upper() in {"OPENSSL_CONF", "OPENSSL_MODULES", "SSLKEYLOGFILE"} for key in os.environ):
        raise TargetError("Clear ambient libpq and OpenSSL overrides before deployment.")


def require_backend_tls(connection):
    if connection.execute(
        "SELECT ssl FROM pg_catalog.pg_stat_ssl WHERE pid = pg_catalog.pg_backend_pid()"
    ).fetchone() != (True,):
        raise TargetError("PostgreSQL backend TLS must be verified before an authorized write.")


def verify_client_tls(connection, *, host, port, dbname, user, ca_path, resolved_address):
    info = connection.info
    # ConnectionInfo.get_parameters() omits values matching the libpq build defaults.
    reviewed = {b"sslmode", b"sslrootcert", b"gssencmode", b"hostaddr"}
    effective = {item.keyword: item.val for item in connection.pgconn.info if item.keyword in reviewed}
    if (
        (info.host, info.port, info.dbname, info.user) != (host, port, dbname, user)
        or effective.get(b"sslmode") != b"verify-full"
        or effective.get(b"sslrootcert") != str(ca_path).encode(info.encoding)
        or effective.get(b"gssencmode") != b"disable"
        or info.hostaddr != resolved_address
        or effective.get(b"hostaddr") != resolved_address.encode("ascii")
        or not connection.pgconn.ssl_in_use
    ):
        raise TargetError("Effective connection parameters or verified client TLS do not match the reviewed target.")


def read_only_session(connection):
    connection.execute("SET TRANSACTION READ ONLY")
    connection.execute("SET LOCAL search_path = pg_catalog, pg_temp")
    connection.execute("SET LOCAL statement_timeout = '8s'")
    connection.execute("SET LOCAL lock_timeout = '2s'")
    if connection.execute("SHOW transaction_read_only").fetchone() != ("on",):
        raise TargetError("A read-only inspection transaction could not be established.")


@contextmanager
def connect_hosted(target, action, password, **approval):
    authorize(action, target, **approval)
    _validate_target(target, action)
    reject_ambient_settings()
    pem = certificate_bytes(target.ca_file, target.ca_sha256)
    try:
        # Select the address from the reviewed hostname. libpq still verifies that hostname against TLS.
        resolved_address = socket.getaddrinfo(target.host, target.port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except (OSError, IndexError):
        raise TargetError("The reviewed Session pooler did not resolve to an IPv4 address.") from None
    with TemporaryDirectory(prefix="wasteoptima-hosted-ca-") as directory:
        ca_path = Path(directory) / "ca.crt"
        ca_path.write_bytes(pem)
        with psycopg.connect(
            host=target.host, hostaddr=resolved_address, port=target.port, dbname=target.database, user=target.pooler_login,
            password=password, connect_timeout=5, sslmode="verify-full", sslrootcert=str(ca_path),
            gssencmode="disable", autocommit=True, prepare_threshold=None,
        ) as connection:
            verify_client_tls(connection, host=target.host, port=target.port, dbname=target.database,
                              user=target.pooler_login, ca_path=ca_path, resolved_address=resolved_address)
            with connection.transaction():
                read_only_session(connection)
                identity = connection.execute(
                    "SELECT current_database(), session_user, current_user, current_setting('server_version_num')"
                ).fetchone()
                if identity[:3] != (target.database, target.login, target.login) or int(identity[3]) // 10000 != 17:
                    raise TargetError("The SQL session identity or PostgreSQL major version differs from the reviewed target.")
                if action in WRITES:
                    require_backend_tls(connection)
            yield connection
