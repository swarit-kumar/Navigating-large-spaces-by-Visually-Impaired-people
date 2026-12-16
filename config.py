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


    # Camera-based wall detection (SegFormer-B0 + wall-mounted object cue)
    WALL_DETECTION_ENABLED = os.getenv('WALL_DETECTION_ENABLED', '1') != '0'
    WALL_SEGFORMER_MODEL = os.getenv(
        'WALL_SEGFORMER_MODEL',
        'nvidia/segformer-b0-finetuned-ade-512-512'
    )
    WALL_SEGFORMER_LOCAL_DIR = os.getenv(
        'WALL_SEGFORMER_LOCAL_DIR',
        str(BASE_DIR / 'models' / 'segformer-b0-ade')
    )
    WALL_SEGMENTATION_SIZE = int(os.getenv('WALL_SEGMENTATION_SIZE', '384'))
    WALL_USE_CUDA = os.getenv('WALL_USE_CUDA', '1') != '0'
    WALL_TORCH_THREADS = int(os.getenv('WALL_TORCH_THREADS', '4'))
    WALL_SMOOTH_WINDOW = int(os.getenv('WALL_SMOOTH_WINDOW', '3'))
    WALL_HISTORY_REQUIRED_RATIO = float(os.getenv('WALL_HISTORY_REQUIRED_RATIO', '0.67'))
    WALL_ALERT_COOLDOWN_SEC = float(os.getenv('WALL_ALERT_COOLDOWN_SEC', '2.0'))

    # Centre-path geometry thresholds. These intentionally ignore ordinary
    # corridor side walls unless they intrude strongly into the lower frame.
    WALL_CENTER_X1 = float(os.getenv('WALL_CENTER_X1', '0.33'))
    WALL_CENTER_X2 = float(os.getenv('WALL_CENTER_X2', '0.67'))
    WALL_CENTER_MIN_RATIO = float(os.getenv('WALL_CENTER_MIN_RATIO', '0.10'))
    WALL_BOUNDARY_MIN_COLUMNS = float(os.getenv('WALL_BOUNDARY_MIN_COLUMNS', '0.35'))
    WALL_BOUNDARY_MIN_Y = float(os.getenv('WALL_BOUNDARY_MIN_Y', '0.34'))
    WALL_AHEAD_SCORE_THRESHOLD = float(os.getenv('WALL_AHEAD_SCORE_THRESHOLD', '0.42'))
    WALL_SIDE_CLOSE_RATIO = float(os.getenv('WALL_SIDE_CLOSE_RATIO', '0.50'))
    # Reserve the spoken STOP for a wall filling almost the entire camera view.
    WALL_STOP_SCREEN_RATIO = float(os.getenv('WALL_STOP_SCREEN_RATIO', '0.85'))
    WALL_STOP_REGION_RATIO = float(os.getenv('WALL_STOP_REGION_RATIO', '0.80'))
    WALL_STOP_CONFIRM_SEC = float(os.getenv('WALL_STOP_CONFIRM_SEC', '0.35'))

    # Small segmentation preview shown in the professor-demo UI.
    WALL_RETURN_PREVIEW = os.getenv('WALL_RETURN_PREVIEW', '1') != '0'
    WALL_PREVIEW_WIDTH = int(os.getenv('WALL_PREVIEW_WIDTH', '480'))

    # Capture rate and time-based wall feedback (seconds, not frame counts).
    DETECTION_MAX_FPS = float(os.getenv('DETECTION_MAX_FPS', '5'))
    DETECTION_MAX_FRAME_AGE_MS = int(os.getenv('DETECTION_MAX_FRAME_AGE_MS', '2500'))
    WALL_CONFIRM_SEC = float(os.getenv('WALL_CONFIRM_SEC', '0.35'))
    WALL_URGENT_CONFIRM_SEC = float(os.getenv('WALL_URGENT_CONFIRM_SEC', '0.10'))
    WALL_CLEAR_CONFIRM_SEC = float(os.getenv('WALL_CLEAR_CONFIRM_SEC', '0.65'))
    WALL_STALE_SEC = float(os.getenv('WALL_STALE_SEC', '2.5'))
    WALL_EMA_TAU_SEC = float(os.getenv('WALL_EMA_TAU_SEC', '0.30'))
    WALL_EXIT_SCORE_THRESHOLD = float(os.getenv('WALL_EXIT_SCORE_THRESHOLD', '0.32'))
    WALL_REMINDER_SEC = float(os.getenv('WALL_REMINDER_SEC', '10'))
    WALL_PATH_TOP_Y = float(os.getenv('WALL_PATH_TOP_Y', '0.35'))
    WALL_PATH_TOP_HALF_WIDTH = float(os.getenv('WALL_PATH_TOP_HALF_WIDTH', '0.12'))
    WALL_PATH_BOTTOM_HALF_WIDTH = float(os.getenv('WALL_PATH_BOTTOM_HALF_WIDTH', '0.26'))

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



config = Config
