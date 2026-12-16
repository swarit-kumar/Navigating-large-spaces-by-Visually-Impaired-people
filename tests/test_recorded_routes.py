"""Persistence and route semantics, including non-sequential tags and reverse turns."""
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, request

from natural_landmark_integration import install_natural_landmarks
from routes.route_data_routes import install_route_editor
from services.natural_landmark_service import LandmarkState
from services.recorded_navigation import DatabaseLandmarks, RecordedNavigation
from services.route_store import RouteStore, Conflict, bearing
from test_natural_integration import texture


class RecordedRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'routes.sqlite3'
        self.store = RouteStore(self.path)

    def edit(self, action, photo=None, **fields):
        snap = self.store.snapshot()
        return self.store.mutate({'layout_id': snap['layout_id'], 'revision': snap['revision'], 'action': action, **fields}, photo)

    def record(self, turns, tags=None):
        tags = tags or [42, 7, 99, 2, 83, 14]
        self.edit('start_recording')
        ids = []
        for index, turn in enumerate(['forward', *turns]):
            g = self.edit('record_step', label=f'Point {index}', turn=turn, tags=str(tags[index]))['graph']
            ids.append(g['recording']['steps'][-1]['node'])
        self.edit('finish_recording')
        return ids

    def test_straight_nonsequential_ids_in_both_directions(self):
        ids = self.record(['forward', 'forward'])
        nav = RecordedNavigation(self.store)
        self.assertEqual(nav.shortest_path(ids[0], ids[-1]), ids)
        self.assertEqual(nav.shortest_path(ids[-1], ids[0]), ids[::-1])
        self.assertEqual([s['turn'] for s in nav.preview(ids[-1], ids[0])['steps']], ['forward', 'forward'])
        self.assertEqual(nav.tags['7']['area'], ids[1])

    def test_u_route_reverses_left_turns_to_right(self):
        ids = self.record(['forward', 'left', 'left'])
        nav = RecordedNavigation(self.store)
        self.assertEqual([x['turn'] for x in nav.preview(ids[0], ids[-1])['steps']], ['forward', 'left', 'left'])
        self.assertEqual([x['turn'] for x in nav.preview(ids[-1], ids[0])['steps']], ['forward', 'right', 'right'])

    def test_zigzag_forward_reverse(self):
        ids = self.record(['forward', 'right', 'left', 'right'])
        nav = RecordedNavigation(self.store)
        self.assertEqual([s['turn'] for s in nav.preview(ids[0], ids[-1])['steps']], ['forward', 'right', 'left', 'right'])
        self.assertEqual([s['turn'] for s in nav.preview(ids[-1], ids[0])['steps']], ['forward', 'left', 'right', 'left'])

    def test_turnaround_is_rotation_not_backwards_walking(self):
        ids = self.record(['forward', 'back'])
        nav = RecordedNavigation(self.store)
        self.assertEqual(nav.preview(ids[0], ids[-1])['steps'][1]['turn'], 'back')
        self.assertIn('Turn around', nav.preview(ids[0], ids[-1])['steps'][1]['instruction'])

    def test_recording_and_data_survive_restart(self):
        self.edit('start_recording', name='Test walk')
        self.edit('record_step', label='Lab', tags='99')
        snap = RouteStore(self.path).snapshot()
        self.assertEqual(snap['graph']['recording']['name'], 'Test walk')
        self.assertEqual(len(snap['graph']['recording']['steps']), 1)

    def test_duplicate_tag_is_atomic_even_with_new_node_and_photo(self):
        self.edit('add_node', label='A', tags='8')
        before = self.store.snapshot()
        with self.assertRaises(ValueError):
            self.edit('add_node', photo=cv2.imencode('.jpg', texture(7))[1].tobytes(), label='B', tags='8')
        self.assertEqual(self.store.snapshot(), before)
        self.assertEqual(self.store.photos(), [])

    def test_undo_removes_created_node_edge_tag_and_photo(self):
        self.edit('start_recording')
        self.edit('record_step', tags='0')
        self.edit('record_step', photo=cv2.imencode('.jpg', texture(7))[1].tobytes(), tags='1', turn='left')
        g = self.edit('undo_step')['graph']
        self.assertEqual(len(g['nodes']), 1)
        self.assertEqual(g['edges'], [])
        self.assertEqual(set(g['tags']), {'0'})
        self.assertEqual(self.store.photos(), [])

    def test_connect_edit_and_delete_updates_both_directions(self):
        ids = self.record(['forward'])
        self.edit('connect', a=ids[0], b=ids[1], heading=90, distance=3)
        nav = RecordedNavigation(self.store)
        self.assertEqual(bearing(nav.graph, ids[1], ids[0]), 270)
        self.edit('disconnect', a=ids[1], b=ids[0])
        nav.reload()
        self.assertEqual(nav.shortest_path(*ids), [])

    def test_route_uses_connections_and_distance_not_node_insertion_order(self):
        ids = self.record(['forward', 'right'])
        self.edit('connect', a=ids[0], b=ids[2], heading=45, distance=0.5)
        self.assertEqual(RecordedNavigation(self.store).shortest_path(ids[0], ids[2]), [ids[0], ids[2]])

    def test_single_floor_import_validation(self):
        snap = self.store.snapshot()
        snap['graph']['floor'] = 'multiple'
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr('route.json', json.dumps(snap))
        with self.assertRaises(ValueError):
            self.store.import_copy(out.getvalue())

    def test_backup_restores_photos_and_recording_as_separate_layout(self):
        self.edit('start_recording')
        g = self.edit('record_step', photo=cv2.imencode('.jpg', texture(9))[1].tobytes(), tags='3')['graph']
        original = self.store.snapshot()['layout_id']
        restored = self.store.import_copy(self.store.export())
        self.assertNotEqual(original, restored['layout_id'])
        self.assertEqual(g, restored['graph'])
        self.assertEqual(len(self.store.photos()), 1)
        self.assertEqual(len(restored['layouts']), 2)

    def test_bad_backup_and_featureless_photo_do_not_create_data(self):
        with self.assertRaises(ValueError):
            self.store.import_copy(b'not a zip')
        with self.assertRaisesRegex(ValueError, 'Too few'):
            self.edit('add_node', photo=cv2.imencode('.jpg', np.zeros((480, 640, 3), np.uint8))[1].tobytes())
        self.assertFalse(self.store.snapshot()['graph']['nodes'])

    def test_optimistic_revision_rejects_stale_edit(self):
        old = self.store.snapshot()
        self.edit('add_node', label='A')
        with self.assertRaises(Conflict):
            self.store.mutate({'action': 'add_node', 'layout_id': old['layout_id'], 'revision': old['revision']})

    def test_aliases_destinations_and_cascade_delete(self):
        g = self.edit('add_node', label='Lab', tags='10', aliases='room 301, laboratory')['graph']
        node = next(iter(g['nodes']))
        self.edit('add_view', id=node, photo=cv2.imencode('.jpg', texture(11))[1].tobytes(), heading=180)
        self.assertEqual(RecordedNavigation(self.store).catalog()[0]['aliases'], ['room 301', 'laboratory'])
        g = self.edit('delete_node', id=node)['graph']
        self.assertFalse(g['nodes'] or g['views'] or g['tags'])
        self.assertEqual(self.store.photos(), [])

    def state_and_nav(self):
        ids = self.record(['forward', 'left'])
        nav, state = RecordedNavigation(self.store), LandmarkState()
        state.destination = nav.select_destination({'id': ids[-1]})
        return ids, nav, state

    def see(self, nav, state, tag=None, status='VISIBLE', view=None):
        state.april = {'status': status, 'best_tag_id': tag}
        state.april_at = time.monotonic()
        nav.observe(state, {'stable_landmark': view, 'confirmed_this_frame': bool(view)}, state.april)
        return nav.update(state)

    def test_one_distinct_tag_confirms_start_after_repeated_frames(self):
        ids, nav, s = self.state_and_nav()
        self.assertEqual(self.see(nav, s, 42)['type'], 'SCANNING')
        result = self.see(nav, s, 42)
        self.assertEqual(result['turn'], 'forward')
        self.assertEqual(result['current_area'], ids[0])

    def test_live_progress_turn_and_arrival(self):
        ids, nav, s = self.state_and_nav()
        for tag in (42, 42, 7, 7):
            result = self.see(nav, s, tag)
        self.assertEqual(result['turn'], 'left')
        self.see(nav, s, 99)
        self.assertTrue(self.see(nav, s, 99)['arrived'])
        self.assertTrue(self.see(nav, s, status='NO_TAG')['arrived'])

    def test_hold_stale_unknown_and_missed_frames_do_not_confirm(self):
        ids, nav, s = self.state_and_nav()
        for tag, status in [(99, 'HOLD'), (99, 'HOLD'), (587, 'VISIBLE'), (42, 'VISIBLE'), (None, 'NO_TAG'), (42, 'VISIBLE')]:
            self.assertFalse(self.see(nav, s, tag, status)['arrived'])
        self.assertIsNone(s.current_area)
        self.see(nav, s, 42)
        s.location_at -= 9
        self.assertEqual(nav.update(s)['type'], 'RELOCALIZE')

    def test_directional_view_controls_orientation_and_tags_correct_place(self):
        ids, nav, s = self.state_and_nav()
        g = self.edit('add_view', id=ids[0], heading=180, photo=cv2.imencode('.jpg', texture(13))[1].tobytes())['graph']
        view = next(iter(g['views']))
        nav.reload()
        result = self.see(nav, s, view=view, status='NO_TAG')
        self.assertEqual(result['turn'], 'back')
        self.see(nav, s, 99, view=view)
        result = self.see(nav, s, 99, view=view)
        self.assertEqual(s.current_area, ids[-1])
        self.assertIsNone(s.heading)  # non-adjacent tag correction must discard old orientation
        self.assertTrue(result['arrived'])

    def test_database_landmarks_match_real_orb_and_reverse_view(self):
        g = self.edit('add_node', label='Poster')['graph']
        node = next(iter(g['nodes']))
        a, b = texture(21), texture(91)
        self.edit('add_view', id=node, heading=0, photo=cv2.imencode('.jpg', a)[1].tobytes())
        self.edit('add_view', id=node, heading=180, photo=cv2.imencode('.jpg', b)[1].tobytes())
        detector, state = DatabaseLandmarks(self.store), LandmarkState()
        detector.detect(b, state)
        result = detector.detect(b, state)
        self.assertTrue(result['confirmed_this_frame'])
        self.assertEqual(self.store.snapshot()['graph']['views'][result['stable_landmark']]['heading'], 180)

    def test_same_place_same_direction_photos_do_not_compete(self):
        g = self.edit('add_node', label='Doorway')['graph']
        node = next(iter(g['nodes']))
        image = texture(31)
        raw = cv2.imencode('.jpg', image)[1].tobytes()
        for _ in range(3):
            self.edit('add_view', id=node, heading=0, photo=raw)
        detector, state = DatabaseLandmarks(self.store), LandmarkState()
        detector.detect(image, state)
        self.assertTrue(detector.detect(image, state)['confirmed_this_frame'])

    def test_identical_photos_at_different_places_remain_ambiguous(self):
        image = texture(31)
        raw = cv2.imencode('.jpg', image)[1].tobytes()
        for name in ('Room one', 'Room two'):
            self.edit('add_node', label=name, photo=raw)
        detector, state = DatabaseLandmarks(self.store), LandmarkState()
        result = detector.detect(image, state)
        self.assertEqual(result['status'], 'AMBIGUOUS')
        self.assertFalse(result['confirmed_this_frame'])

    def test_editor_api_and_new_camera_generation(self):
        app = Flask(__name__)
        @app.post('/localize')
        def frame():
            request.files['frame'].read()
            return jsonify(status='VISIBLE', best_tag_id=42)
        detector, nav = DatabaseLandmarks(self.store), RecordedNavigation(self.store)
        install_natural_landmarks(app, detector, nav)
        install_route_editor(app, self.store)
        client = app.test_client()
        snap = client.get('/data').json
        response = client.post('/data/edit', json={'action': 'add_node', 'label': 'Room', 'tags': '42', 'layout_id': snap['layout_id'], 'revision': snap['revision']})
        self.assertEqual(response.status_code, 200)
        node = next(iter(response.json['graph']['nodes']))
        self.assertEqual(client.post('/natural/destination', json={'id': node}).status_code, 200)
        client.post('/natural/reset', json={'stream_id': 'new'})
        raw = cv2.imencode('.jpg', texture(13))[1].tobytes()
        self.assertEqual(client.post('/localize', data={'stream_id': 'old', 'frame': (io.BytesIO(raw), 'x.jpg')}).status_code, 409)
        for _ in range(2):
            response = client.post('/localize', data={'stream_id': 'new', 'frame': (io.BytesIO(raw), 'x.jpg')})
        self.assertEqual(response.json['hybrid']['current_area'], node)
        self.assertEqual(client.get('/data/export').status_code, 200)

    def test_actual_apriltag_detector_accepts_nonconsecutive_ids(self):
        from services.localization_service import LocalizationService
        detector = LocalizationService()
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
        class Upload:
            def __init__(self, raw): self.raw = raw
            def read(self): return self.raw
        for tag in (42, 7, 99):
            frame = np.full((640, 800), 255, np.uint8)
            frame[120:520, 200:600] = cv2.aruco.generateImageMarker(dictionary, tag, 400)
            result, status = detector.detect_from_upload(Upload(cv2.imencode('.jpg', frame)[1].tobytes()))
            self.assertEqual(status, 200)
            self.assertEqual(result['best_tag_id'], tag)


if __name__ == '__main__':
    unittest.main()
