"""Regression coverage for missed checkpoints and independent tag/landmark failures."""
import io
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from flask import Flask, jsonify

import test_recorded_routes as recorded_tests
from test_natural_integration import texture
from services.localization_service import LocalizationService
from services.natural_landmark_service import LandmarkState
from services.recorded_navigation import DatabaseLandmarks, RecordedNavigation
from natural_landmark_integration import install_natural_landmarks


class RecoveryTests(unittest.TestCase):
    setUp = recorded_tests.RecordedRoutesTests.setUp
    edit = recorded_tests.RecordedRoutesTests.edit
    record = recorded_tests.RecordedRoutesTests.record
    def test_skipped_checkpoint_recovers_after_strong_repeated_match(self):
        ids = self.record(['forward', 'forward', 'left'])
        for i, node in enumerate(ids):
            self.edit('add_view', id=node, heading=0, photo=cv2.imencode('.jpg', texture(i + 60))[1].tobytes())
        nav, state = RecordedNavigation(self.store), LandmarkState()
        state.current_area = ids[0]
        state.location_at = time.monotonic()
        state.destination = nav.select_destination({'id': ids[-1]})
        view = next(k for k,v in nav.graph['views'].items() if v['node']==ids[2])
        detection = dict(stable_landmark=view, confirmed_this_frame=True, inliers=30, inlier_ratio=.8)
        for _ in range(1):
            nav.observe(state,detection,{'status':'NO_TAG'})
            self.assertEqual(state.current_area,ids[0])
        nav.observe(state,detection,{'status':'NO_TAG'})
        self.assertEqual(state.current_area,ids[2])
        self.assertIsNone(state.previous_area)
        self.assertEqual(nav.update(state)['type'],'GUIDANCE')
        self.assertEqual(nav.update(state)['skipped_checkpoints'], [ids[1]])
        self.assertIsNone(state.location_warning)

    def test_weak_jump_and_interrupted_evidence_cannot_recover(self):
        ids = self.record(['forward','forward'])
        self.edit('add_view', id=ids[2], heading=0,photo=cv2.imencode('.jpg',texture(61))[1].tobytes())
        nav,state=RecordedNavigation(self.store),LandmarkState()
        state.current_area=ids[0];state.location_at=time.monotonic()
        view=next(iter(nav.graph['views']))
        d=dict(stable_landmark=view,confirmed_this_frame=True,inliers=9,inlier_ratio=.4)
        for _ in range(5):nav.observe(state,d,{'status':'NO_TAG'})
        self.assertEqual(state.current_area,ids[0])
        d.update(inliers=30,inlier_ratio=.8)
        for _ in range(5):
            nav.observe(state,d,{'status':'NO_TAG'})
            nav.observe(state,{}, {'status':'NO_TAG'})
        self.assertEqual(state.current_area,ids[0])

    def test_tag_failure_still_runs_real_landmark_navigation(self):
        self.edit('add_node',label='Desk',photo=cv2.imencode('.jpg',texture(64))[1].tobytes())
        app=Flask(__name__)
        @app.post('/localize')
        def broken_tag():return jsonify(error='tag backend failed'),500
        install_natural_landmarks(app,DatabaseLandmarks(self.store),RecordedNavigation(self.store))
        client=app.test_client()
        for _ in range(2):
            r=client.post('/localize',data={'frame':(io.BytesIO(cv2.imencode('.jpg',texture(64))[1].tobytes()),'frame.jpg')})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json['status'],'ERROR')
        self.assertEqual(r.json['hybrid']['area_label'],'Desk')
        self.assertEqual(r.json['natural']['status'],'CONFIRMED')


def test_pose_geometry_and_native_solver_disabled():
    service=LocalizationService()
    h=service.tag_size_m/2
    points=np.array([[-h,h,0],[h,h,0],[h,-h,0],[-h,-h,0]],float)
    params=service._camera_params_from_frame(640,480)
    fx,fy,cx,cy=params;K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1]],float)
    for rot in ([0,0,0],[.2,-.4,.1],[0,.6,1.5]):
        t=np.array([.1,-.05,1.2]);r=np.array(rot,dtype=float)
        corners=cv2.projectPoints(points,r,t,K,None)[0].reshape(4,2)
        R,actual=service._estimate_pose(corners,params)
        np.testing.assert_allclose(actual,t,atol=1e-5)
        np.testing.assert_allclose(R,cv2.Rodrigues(r)[0],atol=1e-5)
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    frame=np.full((480,640),255,np.uint8)
    frame[140:340,220:420]=cv2.aruco.generateImageMarker(dictionary,42,200)
    raw=cv2.imencode('.jpg',frame)[1].tobytes()
    with patch.object(service.detector,'detect',wraps=service.detector.detect) as detect:
        result,status=service.detect_from_upload(io.BytesIO(raw))
        assert status==200 and result['best_tag_id']==42 and result['pose_valid']
        assert detect.call_args.kwargs['estimate_tag_pose'] is False
    with patch.object(service,'_estimate_pose',return_value=None):
        result,status=service.detect_from_upload(io.BytesIO(raw))
        assert status==200 and result['best_tag_id']==42
        assert result['range_m'] is None and not result['pose_valid']


def test_reappearing_landmark_requires_confirmation_again():
    state=LandmarkState()
    state.stabilize('view',10);state.stabilize('view',11)
    state.stabilize(None,11.1)
    state.stabilize('view',11.2)
    assert len(state.recent)==1
