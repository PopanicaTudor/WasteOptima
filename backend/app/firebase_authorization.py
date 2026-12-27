import os
import re
from uuid import uuid4

import firebase_admin
from firebase_admin import auth, credentials, db, exceptions
from google.auth.exceptions import GoogleAuthError
from requests.exceptions import RequestException


_BEARER = re.compile(r"(?i:Bearer) +([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)")
_UID = re.compile(r"[^\x00-\x1f\x7f./#$\[\]]{1,128}")
_DATABASE_URL = re.compile(r"https://[a-z0-9-]+\.(?:firebaseio\.com|(?:[a-z0-9-]+\.)?firebasedatabase\.app)/?")
_INVALID_TOKEN = (auth.InvalidIdTokenError, auth.UserDisabledError, auth.UserNotFoundError, ValueError)
_DEPENDENCY_ERROR = (exceptions.FirebaseError, GoogleAuthError, RequestException, OSError)
_RUN_ROLES = ("operator", "analyst")


def _emulator_configured() -> bool:
    return bool(os.getenv("FIREBASE_AUTH_EMULATOR_HOST") or os.getenv("FIREBASE_DATABASE_EMULATOR_HOST"))


def initialize_authorization(config):
    project = config["FIREBASE_PROJECT_ID"]
    database_url = config["FIREBASE_DATABASE_URL"]
    key_path = config["FIREBASE_ADMIN_CREDENTIALS_FILE"]
    if not project or not key_path or not _DATABASE_URL.fullmatch(database_url or "") or _emulator_configured():
        return None
    try:
        credential = credentials.Certificate(key_path)
        if credential.project_id != project:
            return None
        return firebase_admin.initialize_app(
            credential,
            {"projectId": project, "databaseURL": database_url, "httpTimeout": 5},
            name=f"wasteoptima-rest-{uuid4().hex}",
        )
    except (ValueError, *_DEPENDENCY_ERROR):
        return None


def run_read_status(header: str, firebase_app) -> int:
    bearer = _BEARER.fullmatch(header)
    if bearer is None:
        return 401
    if firebase_app is None or _emulator_configured():
        return 503

    try:
        claims = auth.verify_id_token(bearer[1], app=firebase_app, check_revoked=True)
    except _INVALID_TOKEN:
        return 401
    except _DEPENDENCY_ERROR:
        return 503

    uid = claims.get("uid")
    if not isinstance(uid, str) or not _UID.fullmatch(uid):
        return 401
    try:
        role = db.reference(f"user_roles/{uid}", app=firebase_app).get()
    except (ValueError, *_DEPENDENCY_ERROR):
        return 503
    return 200 if role in _RUN_ROLES else 403
