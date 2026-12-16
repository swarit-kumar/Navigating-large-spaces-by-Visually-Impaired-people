from flask import Blueprint, jsonify, request

from services.obstacle_service import ObstacleDetectionService

obstacle_bp = Blueprint('obstacle', __name__)
obstacle_service = ObstacleDetectionService()


@obstacle_bp.route('/detect', methods=['POST'])
def detect():
    if 'frame' not in request.files:
        return jsonify({'error': 'No frame file uploaded'}), 400

    response_body, status_code = obstacle_service.detect_from_upload(request.files['frame'], request.form.get('stream_id'))
    return jsonify(response_body), status_code
