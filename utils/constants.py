USEFUL_CLASSES = [0, 56, 57, 59, 60, 24, 26, 28, 62, 63, 39, 41]

# COCO classes used only as wall-mounted-object evidence.
# 62 = tv, 74 = clock. They are supporting cues, not proof that the path is blocked.
WALL_MOUNTED_CLASS_IDS = [62, 74]
WALL_MOUNTED_CLASS_NAMES = {'tv', 'clock'}

# Place names are supplied by config/natural_building_map.json at localization time.
APRILTAG_TAG_MAP = {}
