from flask import Blueprint, jsonify

from services.wifi_service import WifiFingerprintingService

wifi_bp = Blueprint('wifi', __name__)
wifi_service = WifiFingerprintingService()


@wifi_bp.route('/wifi/status', methods=['GET'])
def wifi_status():
    return jsonify(wifi_service.get_status())
