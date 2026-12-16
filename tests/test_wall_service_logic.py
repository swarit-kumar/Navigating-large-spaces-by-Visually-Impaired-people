import unittest
import numpy as np

from services.wall_service import WallDetectionService


class WallServiceGeometryTests(unittest.TestCase):
    def setUp(self):
        self.service = WallDetectionService()
        # ADE20K ids used by the NVIDIA checkpoint: wall=0, floor=3.
        # These are injected so geometry tests do not need to download the model.
        self.service.wall_label_id = 0
        self.service.floor_label_id = 3

    def test_end_wall_is_blocking(self):
        h, w = 120, 180
        seg = np.full((h, w), 10, dtype=np.uint8)
        # Floor in the lower half.
        seg[72:, :] = 3
        # A broad wall across the centre ending at the floor boundary.
        seg[12:72, 45:135] = 0

        result = self.service._analyze_segmentation_map(seg, [])
        self.assertTrue(result['wall_ahead_raw'])
        self.assertEqual(result['direction_raw'], 'CENTER')
        self.assertGreater(result['boundary_y_ratio'], 0.5)

    def test_normal_side_walls_do_not_block_center(self):
        h, w = 120, 180
        seg = np.full((h, w), 10, dtype=np.uint8)
        seg[36:, :] = 3
        # Strong walls on both sides, but the centre corridor remains floor/open.
        seg[:100, :48] = 0
        seg[:100, 132:] = 0

        result = self.service._analyze_segmentation_map(seg, [])
        self.assertFalse(result['wall_ahead_raw'])


    def test_close_left_wall_is_side_hazard_not_center_block(self):
        h, w = 120, 180
        seg = np.full((h, w), 10, dtype=np.uint8)
        seg[35:, :] = 3
        # A close left wall occupies most of the lower-left region only.
        seg[5:114, :58] = 0

        # Feed three frames so temporal smoothing can stabilize the side cue.
        for now in (0.0, 0.2, 0.4):
            raw = self.service._analyze_segmentation_map(seg, [])
            smoothed = self.service.feedback.update(raw, now=now)

        self.assertFalse(smoothed['wall_ahead'])
        self.assertTrue(smoothed['side_close'])
        self.assertEqual(smoothed['direction'], 'LEFT')

    def test_wall_mounted_object_is_supporting_evidence(self):
        h, w = 120, 180
        seg = np.full((h, w), 10, dtype=np.uint8)
        seg[50:, :] = 3
        cue = {
            'type': 'clock',
            'direction': 'CENTER',
            'confidence': 0.82,
            'area_ratio': 0.01,
            'bbox': [80, 20, 100, 40],
            'reason': 'clock can be wall-mounted',
        }
        result = self.service._analyze_segmentation_map(seg, [cue])
        self.assertTrue(result['object_support'])
        self.assertFalse(result['wall_ahead_raw'])


if __name__ == '__main__':
    unittest.main()
