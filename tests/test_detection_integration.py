import io
import threading
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from flask import Flask
from services.obstacle_service import ObstacleDetectionService


def wall(**changes):
    result = dict(available=True, decision_known=True, pending_hazard=False,
                  wall_ahead=False, side_close=False, priority=0,
                  should_speak=False, speech_text=None, timings={})
    result.update(changes)
    return result


class DetectionIntegrationTests(unittest.TestCase):
    def setUp(self):
        with patch.object(ObstacleDetectionService, '_load_model', return_value=None):
            self.service = ObstacleDetectionService()
        self.service.analyze_frame = lambda frame: (None, [], 0, 'CLEAR', [])
        self.result = wall()
        self.service.wall_service.analyze_frame = lambda frame,cues: self.result
        self.now = 100
        self.clock = patch('services.obstacle_service.time.time', side_effect=lambda:self.now)
        self.clock.start();self.addCleanup(self.clock.stop)
        self.jpg = cv2.imencode('.jpg', np.zeros((120,180,3),np.uint8))[1].tobytes()

    def call(self, stream='test'):
        return self.service.detect_from_upload(io.BytesIO(self.jpg), stream)

    def test_side_wall_never_announces_clear(self):
        self.result = wall(side_close=True, priority=2)
        self.call();self.now+=2
        r,status=self.call()
        self.assertEqual(status,200);self.assertFalse(r['should_speak'])
        self.result=wall();self.now+=1
        r,_=self.call()
        self.assertEqual(r['speech_text'],'Clear.')

    def test_model_failure_and_pending_wall_suppress_clear(self):
        for result in [wall(available=False, decision_known=False),wall(pending_hazard=True)]:
            self.result=result
            self.call();self.now+=2
            r,_=self.call()
            self.assertNotEqual(r['speech_text'],'Clear.')

    def test_wall_priority_and_timing_schema(self):
        self.result=wall(wall_ahead=True, priority=3, should_speak=True, speech_text='Stop. Wall ahead.')
        r,_=self.call()
        self.assertEqual(r['speech_priority'],3)
        self.assertEqual(r['hazard_priority'],3)
        self.assertEqual(r['speech_text'],'Stop. Wall ahead.')
        self.assertIn('yolo_ms',r['timings'])

    def test_overlapping_request_returns_busy(self):
        self.service._request_lock.acquire()
        try: self.assertEqual(self.call()[1],429)
        finally:self.service._request_lock.release()

    def test_simultaneous_obstacle_and_wall_cues_are_both_returned(self):
        best = dict(type='chair', direction='LEFT', risk='MEDIUM',
                    confidence=.9, area_ratio=.2)
        self.service.analyze_frame = lambda frame: (dict(best), [best], 0, 'CLEAR', [])
        self.result = wall(wall_ahead=True, priority=2, should_speak=True,
                           speech_text='Wall ahead. Slow down.')
        r, status = self.call()
        self.assertEqual(status, 200)
        self.assertEqual([m['source'] for m in r['speech_messages']], ['obstacle', 'wall'])
        self.assertIn('chair', r['speech_messages'][0]['text'].lower())
        self.assertEqual(r['speech_messages'][1]['text'], 'Wall ahead. Slow down.')
        self.assertNotIn('avoidance_text', r)

    def test_new_stream_resets_temporal_state(self):
        self.call()
        self.service.wall_service.feedback.state='CENTER_CLOSE'
        self.call('new-session')
        self.assertEqual(self.service.wall_service.feedback.state,'UNKNOWN')

    def test_detect_route_contract(self):
        # Import route with model construction disabled; exercise real Flask upload.
        with patch.object(ObstacleDetectionService, '_load_model', return_value=None):
            from routes import obstacle_routes
        app=Flask(__name__);app.register_blueprint(obstacle_routes.obstacle_bp)
        with patch.object(obstacle_routes, 'obstacle_service', self.service):
            client=app.test_client()
            self.assertEqual(client.post('/detect').status_code,400)
            self.assertEqual(client.post('/detect', data={'frame':(io.BytesIO(b'not image'),'bad.jpg')}).status_code,400)
            r=client.post('/detect',data={'frame':(io.BytesIO(self.jpg),'frame.jpg'),'stream_id':'test'})
            self.assertEqual(r.status_code,200)
            self.assertIn('wall',r.json);self.assertIn('timings',r.json)
