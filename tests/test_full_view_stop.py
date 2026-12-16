import unittest
import numpy as np
from services.wall_service import WallDetectionService

class FullViewStopTests(unittest.TestCase):
    def setUp(self):
        self.s = WallDetectionService()
        self.s.wall_label_id, self.s.floor_label_id = 0, 3

    def decision(self, seg):
        r = self.s._analyze_segmentation_map(seg)
        self.s.feedback.update(r, now=0)
        d = self.s.feedback.update(r, now=.4)
        return r, d, self.s.feedback.speech(d, now=.4)[1]

    def test_small_close_central_patch_never_says_stop(self):
        seg = np.full((120,180), 3, np.uint8)
        seg[10:110,60:120] = 0
        r,d,text = self.decision(seg)
        self.assertTrue(r['wall_ahead_raw'])
        self.assertFalse(r['full_view_wall'])
        self.assertNotEqual(text, 'Stop. Wall ahead.')

    def test_eighty_percent_wall_is_not_full_view(self):
        seg = np.zeros((120,180), np.uint8);seg[-24:] = 3
        r,d,text = self.decision(seg)
        self.assertFalse(r['full_view_wall'])
        self.assertNotEqual(text, 'Stop. Wall ahead.')

    def test_wall_filling_view_confirms_before_stop(self):
        r = self.s._analyze_segmentation_map(np.zeros((120,180),np.uint8))
        self.assertTrue(r['full_view_wall'])
        for t in (0, .1, .2):
            self.assertNotEqual(self.s.feedback.update(r,now=t)['feedback_state'],'CENTER_CLOSE')
        d = self.s.feedback.update(r,now=.4)
        self.assertEqual(self.s.feedback.speech(d,now=.4)[1],'Stop. Wall ahead.')

    def test_open_central_strip_cannot_be_full_view(self):
        seg = np.zeros((120,180),np.uint8);seg[:,78:102] = 3
        r,d,text = self.decision(seg)
        self.assertGreater(r['screen_wall_ratio'],.85)
        self.assertFalse(r['full_view_wall'])
        self.assertNotEqual(text,'Stop. Wall ahead.')

    def test_stop_is_downgraded_when_full_view_evidence_disappears(self):
        self.decision(np.zeros((120,180),np.uint8))
        seg = np.full((120,180),3,np.uint8);seg[10:110,60:120]=0
        r=self.s._analyze_segmentation_map(seg)
        d=self.s.feedback.update(r,now=.5)
        self.assertNotEqual(d['feedback_state'],'CENTER_CLOSE')
        self.assertNotEqual(self.s.feedback.speech(d,now=15)[1],'Stop. Wall ahead.')
