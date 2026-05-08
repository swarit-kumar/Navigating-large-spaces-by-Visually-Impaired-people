from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent


class Config:
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-key')

    # YOLO / obstacle detection
    MODEL_NAME = os.getenv('MODEL_NAME', 'yolov8n.pt')
    MODEL_PATH = os.getenv('MODEL_PATH', str(BASE_DIR / 'models' / MODEL_NAME))
    DETECTION_IMG_SIZE = int(os.getenv('DETECTION_IMG_SIZE', '320'))
    DETECTION_CONF = float(os.getenv('DETECTION_CONF', '0.4'))
    ALERT_COOLDOWN_SEC = float(os.getenv('ALERT_COOLDOWN_SEC', '2.5'))
    SMOOTH_WINDOW = int(os.getenv('SMOOTH_WINDOW', '3'))

    # AprilTag localization
    APRILTAG_FAMILY = os.getenv('APRILTAG_FAMILY', 'tag36h11')
    APRILTAG_TAG_SIZE_M = float(os.getenv('APRILTAG_TAG_SIZE_M', '0.165'))
    APRILTAG_FOV_DEG = float(os.getenv('APRILTAG_FOV_DEG', '70.0'))

    APRILTAG_MIN_DECISION_MARGIN = float(os.getenv('APRILTAG_MIN_DECISION_MARGIN', '25.0'))
    APRILTAG_MAX_HAMMING = int(os.getenv('APRILTAG_MAX_HAMMING', '0'))
    APRILTAG_MAX_RANGE_M = float(os.getenv('APRILTAG_MAX_RANGE_M', '8.0'))

    APRILTAG_BUFFER_LEN = int(os.getenv('APRILTAG_BUFFER_LEN', '5'))
    APRILTAG_EMA_ALPHA = float(os.getenv('APRILTAG_EMA_ALPHA', '0.35'))
    APRILTAG_HOLD_LAST_SECONDS = float(os.getenv('APRILTAG_HOLD_LAST_SECONDS', '0.6'))

    # Wi-Fi fingerprinting
    WIFI_POLL_SECONDS = float(os.getenv('WIFI_POLL_SECONDS', '8.0'))
    WIFI_LIVE_SCANS_PER_PREDICTION = int(os.getenv('WIFI_LIVE_SCANS_PER_PREDICTION', '3'))
    WIFI_SCAN_PAUSE_SECONDS = float(os.getenv('WIFI_SCAN_PAUSE_SECONDS', '0.8'))
    WIFI_DEFAULT_SIGNAL_DBM = int(os.getenv('WIFI_DEFAULT_SIGNAL_DBM', '-100'))
    WIFI_MODEL_PATH = os.getenv('WIFI_MODEL_PATH', str(BASE_DIR / 'models' / 'wifi_classifier.pkl'))
    WIFI_COLUMNS_PATH = os.getenv('WIFI_COLUMNS_PATH', str(BASE_DIR / 'models' / 'columns.pkl'))


config = Config
