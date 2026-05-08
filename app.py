from flask import Flask, render_template
from flask_cors import CORS

from config import config
from routes.localization_routes import localization_bp
from routes.obstacle_routes import obstacle_bp
from routes.wifi_routes import wifi_bp


def create_app():
    app = Flask(__name__, template_folder='templates', static_folder='static')
    app.config.from_object(config)
    CORS(app)

    @app.route('/')
    def index():
        return render_template('index.html')

    app.register_blueprint(localization_bp)
    app.register_blueprint(obstacle_bp)
    app.register_blueprint(wifi_bp)
    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=True)
