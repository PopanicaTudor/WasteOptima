import json
import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import firebase_admin
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from firebase_admin import _auth_client, _token_gen, auth, credentials, exceptions
from google.auth import crypt, jwt
from google.auth.credentials import AnonymousCredentials

from backend.app import create_app, firebase_authorization as authorization, routes

RUN_ID = "00000000-0000-4000-8000-000000000001"
RUN_PATHS = ("/runs", f"/runs/{RUN_ID}",
             *(f"/runs/{RUN_ID}/{name}" for name in ("containers", "vehicles", "routes", "operations")))
TOKEN = "fixture.header.signature"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for name in ("FIREBASE_ADMIN_CREDENTIALS_FILE", "FIREBASE_AUTH_EMULATOR_HOST", "FIREBASE_DATABASE_EMULATOR_HOST"):
        monkeypatch.delenv(name, raising=False)
    app = create_app()
    app.config.update(TESTING=True, DATABASE_URL=None)
    rows = Mock(return_value=[{"run_id": RUN_ID, "container_id": "c", "vehicle_id": "v", "route_id": "r",
                               "operation_id": "o"}])
    monkeypatch.setattr(routes, "fetch_rows", rows)
    return app, rows


@pytest.mark.parametrize("role,status", [
    ("operator", 200), ("analyst", 200), ("administrator", 403),
    (None, 403), ("unknown", 403), ({"role": "operator"}, 403),
])
def test_authorizes_every_run_endpoint_from_the_current_rtdb_role(api, monkeypatch, role, status):
    app, rows = api
    app.extensions["firebase_authorization"] = firebase = object()
    verify = Mock(return_value={"uid": "fixture-user", "role": "operator"})
    reference = Mock()
    reference.return_value.get.return_value = role
    monkeypatch.setattr(auth, "verify_id_token", verify)
    monkeypatch.setattr(authorization.db, "reference", reference)
    for path in RUN_PATHS:
        response = app.test_client().get("/api/v1" + path, headers=HEADERS)
        assert response.status_code == status
        assert response.json.keys() == ({"data"} if status == 200 else {"error"})
    assert rows.call_count == (len(RUN_PATHS) if status == 200 else 0)
    assert reference.call_count == len(RUN_PATHS)
    reference.assert_called_with("user_roles/fixture-user", app=firebase)
    verify.assert_called_with(TOKEN, app=firebase, check_revoked=True)

    reference.return_value.get.return_value = None
    assert app.test_client().get("/api/v1/runs", headers=HEADERS).status_code == 403


@pytest.mark.parametrize("header", ["", "Basic a.b.c", "Bearer", "Bearer invalid", "Bearer a.b.", "Bearer a.b.c, Bearer a.b.c"])
def test_missing_or_malformed_bearer_is_rejected_without_firebase(api, monkeypatch, header):
    app, rows = api
    verify = Mock()
    monkeypatch.setattr(auth, "verify_id_token", verify)
    response = app.test_client().get(f"/api/v1/runs/{RUN_ID}/operations", headers={"Authorization": header})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json["error"]["code"] == "unauthorized"
    verify.assert_not_called()
    rows.assert_not_called()


def test_public_api_and_missing_configuration(api, monkeypatch):
    app, rows = api
    monkeypatch.setattr(routes, "is_database_connected", lambda _url: True)
    for path in ("/health", "/gis/platforms", "/gis/platforms/1"):
        assert app.test_client().get("/api/v1" + path).status_code == 200
    assert rows.call_count == 2
    response = app.test_client().get("/api/v1/runs", headers=HEADERS)
    assert response.status_code == 503
    assert response.json["error"]["code"] == "authorization_unavailable"


def test_admin_initialization_requires_matching_project_and_https_rtdb(monkeypatch):
    for name in ("FIREBASE_AUTH_EMULATOR_HOST", "FIREBASE_DATABASE_EMULATOR_HOST"):
        monkeypatch.delenv(name, raising=False)
    certificate = Mock(return_value=SimpleNamespace(project_id="demo-wasteoptima-test"))
    initialize = Mock()
    monkeypatch.setattr(credentials, "Certificate", certificate)
    monkeypatch.setattr(firebase_admin, "initialize_app", initialize)
    config = {
        "FIREBASE_ADMIN_CREDENTIALS_FILE": "/private/fixture.json",
        "FIREBASE_PROJECT_ID": "demo-wasteoptima-test",
        "FIREBASE_DATABASE_URL": "https://fixture-name.europe-west1.firebasedatabase.app",
    }
    assert authorization.initialize_authorization(config) is initialize.return_value
    assert initialize.call_args.args[1] == {
        "projectId": config["FIREBASE_PROJECT_ID"], "databaseURL": config["FIREBASE_DATABASE_URL"], "httpTimeout": 5,
    }
    assert authorization.initialize_authorization({**config, "FIREBASE_PROJECT_ID": "demo-other"}) is None
    assert authorization.initialize_authorization({**config, "FIREBASE_DATABASE_URL": "http://127.0.0.1:19000"}) is None
    monkeypatch.setenv("FIREBASE_DATABASE_EMULATOR_HOST", "127.0.0.1:19000")
    assert authorization.initialize_authorization(config) is None
    initialize.assert_called_once()


def test_verified_uid_cannot_change_the_role_path(api, monkeypatch):
    app, rows = api
    app.extensions["firebase_authorization"] = object()
    monkeypatch.setattr(auth, "verify_id_token", Mock(return_value={"uid": "another/user"}))
    reference = Mock()
    monkeypatch.setattr(authorization.db, "reference", reference)
    assert app.test_client().get("/api/v1/runs", headers=HEADERS).status_code == 401
    reference.assert_not_called()
    rows.assert_not_called()


@pytest.mark.parametrize("stage", ["auth", "certificates", "roles", "emulator"])
def test_dependency_failures_are_sanitized(api, monkeypatch, caplog, stage):
    app, rows = api
    app.extensions["firebase_authorization"] = object()
    verify = Mock(return_value={"uid": "fixture-user"})
    reference = Mock()
    monkeypatch.setattr(auth, "verify_id_token", verify)
    monkeypatch.setattr(authorization.db, "reference", reference)
    if stage == "auth":
        verify.side_effect = exceptions.UnavailableError("secret diagnostic")
    elif stage == "certificates":
        verify.side_effect = auth.CertificateFetchError("secret diagnostic", None)
    elif stage == "roles":
        reference.return_value.get.side_effect = exceptions.PermissionDeniedError("secret diagnostic")
    else:
        monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:19099")

    response = app.test_client().get("/api/v1/runs", headers=HEADERS)
    assert response.status_code == 503
    assert response.json["error"]["code"] == "authorization_unavailable"
    assert "secret diagnostic" not in response.get_data(as_text=True) + caplog.text
    rows.assert_not_called()


class FixtureCredentials(credentials.Base):
    def get_credential(self):
        return AnonymousCredentials()


@pytest.mark.parametrize("case,status", [
    ("valid", 200), ("expired", 401), ("wrong_project", 401),
    ("bad_signature", 401), ("revoked", 401), ("disabled", 401), ("deleted", 401),
])
def test_admin_sdk_verification_with_offline_signing_fixture(api, monkeypatch, case, status):
    app, _ = api
    project = "demo-wasteoptima-test"
    sdk = firebase_admin.initialize_app(FixtureCredentials(), {"projectId": project}, name=uuid4().hex)
    app.extensions["firebase_authorization"] = sdk
    try:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_key = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption())
        public_key = key.public_key().public_bytes(serialization.Encoding.PEM,
                                                    serialization.PublicFormat.SubjectPublicKeyInfo)
        certificate = SimpleNamespace(status=200, data=json.dumps({"offline-key": public_key.decode()}).encode())
        monkeypatch.setattr(_token_gen.CertificateFetchRequest, "__call__", lambda *_args, **_kwargs: certificate)
        issued = int(time.time()) - 10
        account = Mock(return_value=SimpleNamespace(
            disabled=case == "disabled", tokens_valid_after_timestamp=(issued + 1) * 1000 if case == "revoked" else 0,
        ))
        if case == "deleted":
            account.side_effect = auth.UserNotFoundError("secret diagnostic")
        monkeypatch.setattr(_auth_client.Client, "get_user", account)
        reference = Mock()
        reference.return_value.get.return_value = "operator"
        monkeypatch.setattr(authorization.db, "reference", reference)
        audience = "demo-other-project" if case == "wrong_project" else project
        claims = {
            "iss": f"https://securetoken.google.com/{audience}", "aud": audience, "sub": "fixture-user",
            "iat": issued, "auth_time": issued, "exp": issued + (1 if case == "expired" else 600),
        }
        token = jwt.encode(crypt.RSASigner.from_string(private_key), claims, key_id="offline-key").decode()
        if case == "bad_signature":
            prefix, signature = token.rsplit(".", 1)
            token = prefix + "." + ("B" if signature[0] == "A" else "A") + signature[1:]
        response = app.test_client().get("/api/v1/runs", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == status
        assert reference.call_count == (1 if status == 200 else 0)
        assert "secret diagnostic" not in response.get_data(as_text=True)
    finally:
        firebase_admin.delete_app(sdk)
