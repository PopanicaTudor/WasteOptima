import logging

from flask import Flask

from .config import load_config
from .firebase_authorization import initialize_authorization
from .routes import api


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(load_config())
    # Psycopg diagnostics can include connection details and server errors.
    logging.getLogger("psycopg").disabled = True
    app.extensions["firebase_authorization"] = initialize_authorization(app.config)
    app.register_blueprint(api, url_prefix="/api/v1")
    return app
