import psycopg

CONNECT_TIMEOUT_SECONDS = 5


def is_database_connected(database_url: str | None) -> bool:
    if not database_url or not database_url.strip():
        return False

    try:
        with psycopg.connect(
            database_url, connect_timeout=CONNECT_TIMEOUT_SECONDS, autocommit=True
        ) as connection:
            connection.execute("SELECT 1")
    except psycopg.Error:
        return False

    return True
