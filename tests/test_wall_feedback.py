import unittest
from unittest.mock import patch
import numpy as np
from config import Config
from services.wall_feedback import WallFeedback
from services.wall_service import WallDetectionService


def raw(score=.8, boundary=.55, direction='CENTER', observable=True, full_view=False):
    ahead = direction == 'CENTER'
    return dict(full_view_wall=full_view, geometry_score=score, wall_score_raw=score,
                ahead_geometry_valid=ahead, wall_ahead_raw=ahead,
                boundary_y_ratio=boundary, direction_raw=direction,
                proximity_raw=('CLOSE' if boundary >= .66 else 'MEDIUM') if ahead else 'CLOSE' if direction else 'NONE',
                path_observable=observable)


class FeedbackTests(unittest.TestCase):
    def test_one_frame_does_not_alert(self):
        self.assertFalse(WallFeedback().update(raw(), now=0)['wall_ahead'])

    def test_confirmation_time_at_different_fps(self):
        for step in (.05, .1, .2):
            f = WallFeedback()
            first = None
            for now in np.arange(0, 1, step):
                if f.update(raw(), now=float(now))['wall_ahead']:
                    first = float(now)
                    break
            self.assertGreaterEqual(first + 1e-8, Config.WALL_CONFIRM_SEC)
            self.assertLess(first, Config.WALL_CONFIRM_SEC + step + .001)

    def test_urgent_escalation_bypasses_cooldown(self):
        f = WallFeedback()
        f.update(raw(), now=0)
        d = f.update(raw(), now=.4)
        self.assertTrue(f.speech(d, now=.4)[0])
        f.update(raw(boundary=.8, full_view=True), now=.45)
        d = f.update(raw(boundary=.8, full_view=True), now=.81)
        self.assertEqual(f.speech(d, now=.81), (True, 'Stop. Wall ahead.'))

    def test_reminder_and_sustained_clear(self):
        f = WallFeedback(); f.update(raw(), now=0)
        d = f.update(raw(), now=.4)
        f.speech(d, now=.4)
        self.assertFalse(f.speech(d, now=1)[0])
        self.assertTrue(f.speech(d, now=10.5)[0])
        self.assertTrue(f.update(raw(score=0, direction=''), now=.5)['wall_ahead'])
        self.assertEqual(f.update(raw(score=0, direction=''), now=1.2)['feedback_state'], 'CLEAR')

    def test_no_floor_or_wall_is_unknown(self):
        f = WallFeedback()
        self.assertEqual(f.update(raw(score=0, direction='', observable=False), now=0)['feedback_state'], 'UNKNOWN')

    def test_stale_gap_requires_reconfirmation(self):
        f = WallFeedback(); f.update(raw(), now=0); f.update(raw(), now=.4)
        self.assertFalse(f.update(raw(), now=4)['wall_ahead'])

    def test_hysteresis_holds_wall_below_entry_threshold(self):
        f = WallFeedback(); f.update(raw(), now=0); f.update(raw(), now=.4)
        low = raw(score=.36)
        low['wall_ahead_raw'] = False
        for now in (.6, .8, 1, 1.2):
            d = f.update(low, now=now)
        self.assertTrue(d['wall_ahead'])

    def test_side_alert_has_no_unchecked_turn(self):
        f = WallFeedback(); f.update(raw(direction='LEFT'), now=0)
        d = f.update(raw(direction='LEFT'), now=.4)
        self.assertEqual(f.speech(d, now=.4)[1], 'Wall close on the left.')

    def test_both_side_alert(self):
        f = WallFeedback(); f.update(raw(direction='BOTH'), now=0)
        d = f.update(raw(direction='BOTH'), now=.4)
        self.assertTrue(d['side_close']); self.assertFalse(d['wall_ahead'])


class GeometryAndFailureTests(unittest.TestCase):
    def setUp(self):
        self.s = WallDetectionService()
        self.s.wall_label_id, self.s.floor_label_id = 0, 3

    def test_disconnected_floor_does_not_count_as_near_path(self):
        seg = np.full((120,180), 10, np.uint8)
        seg[40:70, 60:120] = 3
        r = self.s._analyze_segmentation_map(seg)
        self.assertFalse(r['path_observable'])
        self.assertFalse(r['wall_ahead_raw'])

    def test_all_wall_is_close_even_without_floor(self):
        r = self.s._analyze_segmentation_map(np.zeros((120,180), np.uint8))
        self.assertTrue(r['wall_ahead_raw'])
        self.assertEqual(r['proximity_raw'], 'CLOSE')

    def test_corridor_sides_do_not_create_side_alert(self):
        seg = np.full((120,180), 3, np.uint8)
        seg[:100,:48] = 0; seg[:100,132:] = 0
        r = self.s._analyze_segmentation_map(seg)
        self.assertEqual(r['direction_raw'], '')

    def test_model_failure_is_unknown(self):
        self.s.model_error = 'test failure'
        r = self.s.analyze_frame(np.zeros((120,180,3), np.uint8))
        self.assertFalse(r['available']); self.assertFalse(r['decision_known'])
        self.assertEqual(r['feedback_state'], 'UNKNOWN')
        self.assertFalse(r['should_speak'])

    def test_inference_failure_clears_tracking(self):
        self.s.model_loaded = True
        self.s.feedback.update(raw(), now=0); self.s.feedback.update(raw(), now=.4)
        with patch.object(self.s, '_segment', side_effect=RuntimeError('test')):
            r = self.s.analyze_frame(np.zeros((120,180,3), np.uint8))
        self.assertEqual(r['model_state'], 'INFERENCE_ERROR')
        self.assertEqual(self.s.feedback.state, 'UNKNOWN')

    def test_preview_does_not_mutate_frame_or_masks(self):
        frame = np.full((120,640,3), 100, np.uint8)
        wall = np.zeros((120,640),bool); wall[:60] = True
        floor = ~wall
        copies = [a.copy() for a in (frame,wall,floor)]
        self.assertTrue(self.s._build_preview(frame,wall,floor).startswith('data:image/jpeg;base64,'))
        for a,b in zip((frame,wall,floor),copies): self.assertTrue(np.array_equal(a,b))
