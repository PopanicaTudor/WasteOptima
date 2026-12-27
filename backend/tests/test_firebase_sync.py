import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from firebase_admin import exceptions

from backend.firebase_sync import __main__ as config, publisher


def projection(run, version, **fields):
    return {"run_id": str(run), "schema_version": 1, "state_version": str(version), "status": "running", **fields}


@pytest.mark.parametrize(("remote", "expected"), [
    (None, "published"), (9, "published"), (10, "unchanged"), (11, "remote version is newer"),
])
def test_transaction_orders_versions_and_avoids_equal_version_writes(monkeypatch, remote, expected):
    run = uuid4()
    current = None if remote is None else projection(run, remote)
    writes = []
    reference = Mock()
    reference.return_value.transaction.side_effect = lambda update: writes.append(update(current))
    monkeypatch.setattr(publisher.db, "reference", reference)
    app = object()
    if expected == "remote version is newer":
        with pytest.raises(publisher.ProjectionConflict, match=expected):
            publisher.publish_run(app, run, projection(run, 10))
    else:
        assert publisher.publish_run(app, run, projection(run, 10)) == expected
    assert writes == ([projection(run, 10)] if expected == "published" else [])
    reference.assert_called_once_with(f"/runs/{run}", app=app)


@pytest.mark.parametrize("changes", [
    {"schema_version": 2}, {"run_id": "unrelated"}, {"state_version": None}, {"state_version": 9}, {"state_version": "09"},
    {"state_version": "9223372036854775808"}, {"status": "completed"},
])
def test_malformed_and_divergent_remote_state_is_left_intact(monkeypatch, changes):
    run = uuid4()
    remote = projection(run, 10) | changes
    reference = Mock()
    reference.return_value.transaction.side_effect = lambda update: update(remote)
    monkeypatch.setattr(publisher.db, "reference", reference)
    with pytest.raises(publisher.ProjectionConflict):
        publisher.publish_run(object(), run, projection(run, 10))


def test_transaction_checks_again_when_a_concurrent_writer_wins(monkeypatch):
    run = uuid4()
    reference = Mock()
    first_write = []

    def transaction(update):
        first_write.append(update(projection(run, 9)))
        # Firebase retries the callback with the winner's freshly committed value.
        return update(projection(run, 11))

    reference.return_value.transaction.side_effect = transaction
    monkeypatch.setattr(publisher.db, "reference", reference)
    with pytest.raises(publisher.ProjectionConflict, match="remote version is newer"):
        publisher.publish_run(object(), run, projection(run, 10))
    assert first_write == [projection(run, 10)]


def test_retry_coalesces_to_latest_version_and_keeps_other_runs_independent(monkeypatch, caplog):
    first, second = uuid4(), uuid4()
    versions = {first: 1, second: 3}
    now = 0
    attempts = []
    available = False

    def publish(_app, run, data):
        attempts.append((run, data["state_version"]))
        if run == first and not available:
            raise exceptions.UnavailableError("private diagnostic")

    sync = publisher.Synchronizer(object(), clock=lambda: now)
    monkeypatch.setattr(publisher, "read_versions", lambda _db: versions.copy())
    monkeypatch.setattr(publisher, "read_run", lambda _db, run: projection(run, versions[run]))
    monkeypatch.setattr(publisher, "publish_run", publish)
    sync.tick(None)
    assert sync.synced == {second: 3}
    assert sync.pending[first] == (1, 2)

    versions[first] = 4
    sync.tick(None)
    assert attempts == [(first, "1"), (second, "3")]
    for now in (1, 3, 7, 15, 31, 61):
        sync.tick(None)
    assert sync.pending[first] == (91, 30)

    available = True
    now = 91
    sync.tick(None)
    assert sync.synced == {first: 4, second: 3}
    assert not sync.pending
    assert attempts[-1] == (first, "4")
    assert "private diagnostic" not in caplog.text
    # A new worker revisits every persisted run even without a new notification.
    restarted = publisher.Synchronizer(object())
    restarted.tick(None)
    assert attempts[-2:] == [(first, "4"), (second, "3")]


def test_publisher_setup_checks_service_account_identity_and_project(tmp_path, monkeypatch):
    for name in ("FIREBASE_AUTH_EMULATOR_HOST", "FIREBASE_DATABASE_EMULATOR_HOST"):
        monkeypatch.delenv(name, raising=False)
    reader = tmp_path / "reader.json"
    writer = tmp_path / "writer.json"
    reader.write_text(json.dumps({
        "type": "service_account", "project_id": "demo-project", "client_email": "reader@example.test",
    }), encoding="utf-8")
    writer.touch()
    (tmp_path / "firebase.env").write_text(
        "WASTEOPTIMA_FIREBASE_PROJECT_ID=demo-project\n"
        "WASTEOPTIMA_FIREBASE_DATABASE_URL=https://demo.firebaseio.com\n"
        f"WASTEOPTIMA_FIREBASE_ADMIN_FILE='{reader.as_posix()}'\n", encoding="utf-8",
    )
    profile = tmp_path / "firebase-publisher.env"
    profile.write_text(f"WASTEOPTIMA_FIREBASE_PUBLISHER_FILE='{writer.as_posix()}'\n", encoding="utf-8")
    credential = Mock(project_id="demo-project", service_account_email="writer@example.test")
    monkeypatch.setattr(config.credentials, "Certificate", Mock(return_value=credential))
    initialize, delete = Mock(), Mock()
    monkeypatch.setattr(config.firebase_admin, "initialize_app", initialize)
    monkeypatch.setattr(config.firebase_admin, "delete_app", delete)
    with config.publisher_app(profile) as app:
        assert app is initialize.return_value
    delete.assert_called_once_with(app)
    assert initialize.call_args.args[1] == {
        "projectId": "demo-project", "databaseURL": "https://demo.firebaseio.com", "httpTimeout": 5,
    }

    credential.service_account_email = "reader@example.test"
    with pytest.raises(ValueError, match="separate"):
        with config.publisher_app(profile):
            pytest.fail("The REST reader credential was accepted as publisher.")
    credential.project_id = "another-project"
    credential.service_account_email = "writer@example.test"
    with pytest.raises(ValueError, match="same|separate"):
        with config.publisher_app(profile):
            pytest.fail("A foreign service account was accepted.")
    monkeypatch.setenv("FIREBASE_DATABASE_EMULATOR_HOST", "127.0.0.1:19000")
    with pytest.raises(ValueError, match="Emulator"):
        with config.publisher_app(profile):
            pytest.fail("The production launcher accepted an emulator override.")
