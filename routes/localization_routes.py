from flask import Blueprint, jsonify, request

from services.localization_service import LocalizationService
import threading

localization_bp = Blueprint('localization', __name__)
localization_service = LocalizationService()
localization_lock = threading.Lock()


@localization_bp.route('/location', methods=['GET'])
def location():
    return jsonify({'location': localization_service.get_location()})


@localization_bp.route('/localize', methods=['POST'])
def localize():
    if 'frame' not in request.files:
        return jsonify({'error': 'No frame file uploaded'}), 400

    with localization_lock:
        response_body, status_code = localization_service.detect_from_upload(request.files['frame'])
    return jsonify(response_body), status_code
