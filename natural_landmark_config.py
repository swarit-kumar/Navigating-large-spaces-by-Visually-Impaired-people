"""Independent settings for the additive natural-landmark module."""
from pathlib import Path


class NaturalConfig:
    BASE_DIR = Path(__file__).resolve().parent
    LANDMARK_DIR = BASE_DIR / "landmarks"
    MAP_PATH = BASE_DIR / "config" / "natural_building_map.json"
    FRAME_WIDTH = 640
    FRAME_HEIGHT = 480
    ORB_FEATURES = 800
    RATIO_THRESHOLD = 0.75
    MIN_GOOD_MATCHES = 10
    MIN_INLIERS = 8
    MIN_INLIER_RATIO = 0.35
    CONFIRM_FRAMES = 2
    HOLD_SECONDS = 1.2
    SESSION_TTL_SECONDS = 3600
