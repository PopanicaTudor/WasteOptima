from contextlib import contextmanager

import pytest

from database.migrate import run_migrations
from database.test_connection import connect_fixture


@contextmanager
def owner_transaction():
    with connect_fixture() as connection, connection.transaction(force_rollback=True):
        connection.execute("SET LOCAL ROLE wasteoptima_owner")
        yield connection


@pytest.fixture
def fresh():
    # An administrative reset is permitted exclusively on the verified disposable fixture.
    with connect_fixture("postgres") as connection, connection.transaction():
        connection.execute("DROP SCHEMA wasteoptima CASCADE")
        connection.execute("CREATE SCHEMA wasteoptima AUTHORIZATION wasteoptima_owner")
        connection.execute("REVOKE ALL ON SCHEMA wasteoptima FROM PUBLIC")
        connection.execute("GRANT USAGE ON SCHEMA wasteoptima TO wasteoptima_app")


@pytest.fixture
def migrated(fresh):
    assert run_migrations().applied_now == 4


@pytest.fixture
def owner(migrated):
    with owner_transaction() as connection:
        yield connection
