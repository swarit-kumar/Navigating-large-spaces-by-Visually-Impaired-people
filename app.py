from flask import Flask, render_template
from flask_cors import CORS
import os
from pathlib import Path

from config import config
from routes.localization_routes import localization_bp
from routes.obstacle_routes import obstacle_bp


def create_app():
    app = Flask(__name__, template_folder='templates', static_folder='static')
    app.json.sort_keys = False
    app.config.from_object(config)
    app.config['MAX_CONTENT_LENGTH'] = 45 * 1024 * 1024
    CORS(app)

    @app.route('/')
    def index():
        return render_template('index.html', detection_max_fps=config.DETECTION_MAX_FPS,
                               detection_max_frame_age_ms=config.DETECTION_MAX_FRAME_AGE_MS)

    app.register_blueprint(localization_bp)
    app.register_blueprint(obstacle_bp)
    from natural_landmark_integration import install_natural_landmarks
    from services.route_store import RouteStore
    from services.recorded_navigation import DatabaseLandmarks, RecordedNavigation
    from routes.route_data_routes import install_route_editor
    store = RouteStore(Path(os.getenv('BTP_DATA_DIR', str(Path(__file__).resolve().parent / 'data'))) / 'navigation.sqlite3')
    install_natural_landmarks(app, DatabaseLandmarks(store), RecordedNavigation(store))
    install_route_editor(app, store)
    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=False, threaded=True)
