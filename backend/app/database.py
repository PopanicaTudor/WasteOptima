import psycopg
from psycopg.rows import dict_row

CONNECT_TIMEOUT_SECONDS = 5


def _connect(database_url: str | None, **options):
    if not database_url or not database_url.strip():
        raise psycopg.OperationalError("Database is not configured.")
    return psycopg.connect(database_url, connect_timeout=CONNECT_TIMEOUT_SECONDS, autocommit=True, **options)


def is_database_connected(database_url: str | None) -> bool:
    try:
        with _connect(database_url) as connection:
            connection.execute("SELECT 1")
    except psycopg.Error:
        return False

    return True


def fetch_rows(database_url: str | None, query: str, params: tuple = ()) -> list[dict]:
    with _connect(database_url, row_factory=dict_row) as connection:
        return connection.execute(query, params, binary=True).fetchall()
