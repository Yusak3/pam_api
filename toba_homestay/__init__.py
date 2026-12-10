"""Flask application factory for Toba Homestay."""
from flask import Flask, g
from flask_cors import CORS

from .database import get_db, init_db


def create_app(*, initialize_database: bool = True) -> Flask:
    app = Flask(__name__)
    CORS(app)

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    from .routes.auth_routes import bp as auth_bp
    from .routes.guest_routes import bp as guest_bp
    from .routes.manager_routes import bp as manager_bp
    from .routes.owner_routes import bp as owner_bp
    from .routes.public_routes import bp as public_bp
    from .routes.shared_routes import bp as shared_bp
    from .routes.webhook_routes import bp as webhook_bp

    for blueprint in (auth_bp, public_bp, shared_bp, guest_bp, manager_bp, owner_bp, webhook_bp):
        app.register_blueprint(blueprint)

    if initialize_database:
        with app.app_context():
            init_db()
    return app
