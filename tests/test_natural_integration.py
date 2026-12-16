"""Synthetic feature/route and Flask contract tests; no camera required."""
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from flask import Flask, jsonify, request

from natural_landmark_integration import install_natural_landmarks
from services.natural_landmark_service import LandmarkState, NaturalLandmarkService
from services.natural_navigation_service import NaturalNavigationService


def texture(seed):
    rng = np.random.default_rng(seed)
    image = np.full((480, 640, 3), 235, np.uint8)
    for _ in range(230):
        x, y = rng.integers([10, 10], [610, 450])
        color = tuple(int(v) for v in rng.integers(0, 230, 3))
        cv2.rectangle(image, (x, y), (x + 15, y + 17), color, -1)
    cv2.putText(image, f'LANDMARK TEST {seed}', (55, 235), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
    return image


class NaturalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.refs = root / 'landmarks'
        self.frames = {'P1': texture(7), 'P2': texture(42), 'P3': texture(91)}
        for area, image in self.frames.items():
            (self.refs / area).mkdir(parents=True)
            cv2.imwrite(str(self.refs / area / 'reference.jpg'), image)
        self.map_path = root / 'map.json'
        self.map_path.write_text(json.dumps({
            'areas': {'P1': {'label': 'West', 'neighbors': ['P2']},
                      'P2': {'label': 'Middle', 'neighbors': ['P1', 'P3']},
                      'P3': {'label': 'East', 'neighbors': ['P2']}},
            'tags': {'0': {'area': 'P3', 'location': 'Test destination'}},
            'destinations': {'B313': {'area': 'P3', 'tag_id': 0}},
        }))
        self.detector = NaturalLandmarkService(self.refs)
        self.nav = NaturalNavigationService(self.map_path)
        self.state = LandmarkState()
        self.state.location_at = time.monotonic()
        self.state.tag_confirmed = True

    def make_app(self):
        app = Flask(__name__)
        app.testing = True
        self.april = {'status': 'NO_TAG', 'best_tag_id': None,
                      'location_text': 'No AprilTag detected yet.', 'should_announce': False}
        @app.post('/localize')
        def original_localize():
            if 'frame' not in request.files:
                return jsonify(error='No frame file uploaded'), 400
            raw = request.files['frame'].read()
            if cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) is None:
                return jsonify(error='Invalid image frame'), 400
            return jsonify(self.april)
        @app.post('/detect')
        def original_detect():
            return jsonify(wall={'wall_ahead': True}, speech_text='Stop. Wall ahead.', speech_priority=3)
        install_natural_landmarks(app, self.detector, self.nav)
        return app

    def send(self, client, frame=None):
        image = self.frames['P1'] if frame is None else frame
        jpg = cv2.imencode('.jpg', image)[1].tobytes()
        return client.post('/localize', data={'frame': (io.BytesIO(jpg), 'frame.jpg')})

    def test_real_orb_requires_two_confirmations(self):
        first = self.detector.detect(self.frames['P1'], self.state)
        second = self.detector.detect(self.frames['P1'], self.state)
        self.assertEqual(first['raw_landmark'], 'P1')
        self.assertIsNone(first['stable_landmark'])
        self.assertEqual(second['stable_landmark'], 'P1')
        self.assertGreaterEqual(second['inliers'], 8)

    def test_real_orb_perspective_verification(self):
        src = np.float32([[0, 0], [639, 0], [639, 479], [0, 479]])
        dst = np.float32([[25, 15], [610, 30], [622, 450], [20, 465]])
        image = cv2.warpPerspective(self.frames['P2'], cv2.getPerspectiveTransform(src, dst), (640, 480))
        data = self.detector.detect(image, self.state)
        self.assertEqual(data['raw_landmark'], 'P2')
        self.assertGreaterEqual(data['inlier_ratio'], .35)

    def test_blank_does_not_match(self):
        data = self.detector.detect(np.zeros((480, 640, 3), np.uint8), self.state)
        self.assertIsNone(data['raw_landmark'])

    def test_hold_expires_but_last_known_area_remains(self):
        self.state.current_area = 'P1'
        self.state.stabilize('P1', 10)
        self.state.stabilize('P1', 10.7)
        self.assertEqual(self.state.stabilize(None, 11), 'P1')
        self.assertIsNone(self.state.stabilize(None, 12))
        self.assertEqual(self.state.current_area, 'P1')

    def test_missed_frame_interrupts_confirmation(self):
        self.state.stabilize('P1', 10)
        self.state.stabilize(None, 10.5)
        self.assertIsNone(self.state.stabilize('P1', 11))

    def test_area_route_progresses(self):
        self.state.destination = self.nav.select_destination({'type': 'node', 'id': 'B313'})
        self.state.current_area = 'P1'
        self.assertEqual(self.nav.update(self.state)['route'], ['P1', 'P2', 'P3'])
        self.state.current_area = 'P2'
        self.assertEqual(self.nav.update(self.state)['route'], ['P2', 'P3'])
        self.state.current_area = 'P3'
        self.assertEqual(self.nav.update(self.state)['type'], 'FIND_TAG')
        self.assertFalse(self.nav.update(self.state)['arrived'])

    def test_only_exact_fresh_visible_tag_confirms_destination(self):
        self.state.destination = self.nav.select_destination({'type': 'tag', 'id': '0'})
        self.state.current_area = 'P3'
        for status, tag, age, expected in [('VISIBLE', 1, 0, False), ('HOLD', 0, 0, False),
                                          ('VISIBLE', 0, 5, False), ('VISIBLE', 0, 0, True)]:
            self.state.april = {'status': status, 'best_tag_id': tag}
            self.state.april_at = time.monotonic() - age
            self.assertEqual(self.nav.update(self.state)['arrived'], expected)

    def test_area_destination_needs_no_tag(self):
        self.state.current_area = 'P2'
        self.state.destination = self.nav.select_destination({'type': 'area', 'id': 'P2'})
        self.assertTrue(self.nav.update(self.state)['arrived'])

    def test_no_tag_mapping_does_not_claim_room_arrival(self):
        self.nav.destinations['B313']['tag_id'] = None
        self.state.destination = self.nav.select_destination({'type': 'node', 'id': 'B313'})
        self.state.current_area = 'P3'
        self.assertEqual(self.nav.update(self.state)['type'], 'TAG_NOT_CONFIGURED')

    def test_unknown_room_mapping_is_explicit(self):
        with self.assertRaisesRegex(ValueError, 'Map destination A320'):
            self.nav.select_destination({'type': 'node', 'id': 'A320'})

    def test_unreachable_area_is_not_arrival(self):
        self.nav.areas['P1']['neighbors'] = []
        self.state.current_area = 'P1'
        self.state.destination = self.nav.select_destination({'type': 'area', 'id': 'P3'})
        self.assertEqual(self.nav.update(self.state)['type'], 'NO_ROUTE')

    def test_localize_preserves_original_fields_and_consumed_upload(self):
        client = self.make_app().test_client()
        first = self.send(client)
        second = self.send(client)
        self.assertEqual(second.status_code, 200)
        for key, value in self.april.items():
            self.assertEqual(second.json[key], value)
        self.assertIsNone(first.json['hybrid']['current_area'])
        self.assertEqual(second.json['hybrid']['current_area'], 'P1')

    def test_apriltag_corrects_after_two_frames(self):
        client = self.make_app().test_client()
        self.april.update(status='VISIBLE', best_tag_id=0, location_text='Test destination')
        blank = np.zeros((480, 640, 3), np.uint8)
        self.assertIsNone(self.send(client, blank).json['hybrid']['current_area'])
        self.assertEqual(self.send(client, blank).json['hybrid']['current_area'], 'P3')
        self.send(client)
        self.assertEqual(self.send(client).json['hybrid']['current_area'], 'P3')

    def test_browser_sessions_are_independent(self):
        app = self.make_app()
        a, b = app.test_client(), app.test_client()
        self.send(a)
        self.send(a)
        self.assertEqual(a.get('/natural/status').json['hybrid']['current_area'], 'P1')
        self.assertIsNone(b.get('/natural/status').json['hybrid']['current_area'])

    def test_detection_response_is_untouched(self):
        client = self.make_app().test_client()
        self.assertEqual(client.post('/detect').json,
                         {'wall': {'wall_ahead': True}, 'speech_text': 'Stop. Wall ahead.', 'speech_priority': 3})

    def test_localize_errors_are_untouched(self):
        client = self.make_app().test_client()
        self.assertEqual(client.post('/localize').status_code, 400)
        bad = client.post('/localize', data={'frame': (io.BytesIO(b'bad'), 'bad.jpg')})
        self.assertEqual(bad.json, {'error': 'Invalid image frame'})

    def test_extension_failure_keeps_apriltag_result(self):
        client = self.make_app().test_client()
        with patch.object(self.detector, 'detect', side_effect=RuntimeError('test failure')):
            result = self.send(client)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['status'], self.april['status'])
        self.assertEqual(result.json['natural']['status'], 'ERROR')

    def test_destination_api_and_clear(self):
        client = self.make_app().test_client()
        self.assertEqual(client.post('/natural/destination', json=['invalid']).status_code, 400)
        self.assertEqual(client.post('/natural/destination', json={'type': 'node', 'id': 'A320'}).status_code, 400)
        self.send(client); self.send(client)
        r = client.post('/natural/destination', json={'type': 'node', 'id': 'B313'})
        self.assertEqual(r.json['natural_navigation']['route'], ['P1', 'P2', 'P3'])
        self.assertFalse(client.delete('/natural/destination').json['natural_navigation']['active'])

    def test_reload_resets_temporal_state(self):
        client = self.make_app().test_client()
        self.send(client); self.send(client)
        self.assertTrue(client.post('/natural/reload').json['success'])
        self.assertIsNone(client.get('/natural/status').json['hybrid']['current_area'])


if __name__ == '__main__':
    unittest.main()
