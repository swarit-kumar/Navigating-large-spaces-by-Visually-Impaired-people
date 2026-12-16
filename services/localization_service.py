import math
import time
from collections import deque

import cv2
import numpy as np
from pupil_apriltags import Detector

from config import Config
from utils.constants import APRILTAG_TAG_MAP


class SmoothValue:
    def __init__(self, maxlen=5, alpha=0.35):
        self.buf = deque(maxlen=maxlen)
        self.alpha = alpha
        self.ema = None

    def update(self, value):
        self.buf.append(float(value))
        med = float(np.median(self.buf))
        if self.ema is None:
            self.ema = med
        else:
            self.ema = self.alpha * med + (1.0 - self.alpha) * self.ema
        return self.ema

    def get(self):
        return self.ema


class LocalizationService:
    def __init__(self):
        self.tag_map = APRILTAG_TAG_MAP
        self.tag_size_m = Config.APRILTAG_TAG_SIZE_M
        self.fov_deg = Config.APRILTAG_FOV_DEG
        self.min_decision_margin = Config.APRILTAG_MIN_DECISION_MARGIN
        self.max_hamming = Config.APRILTAG_MAX_HAMMING
        self.max_range_m = Config.APRILTAG_MAX_RANGE_M
        self.hold_last_seconds = Config.APRILTAG_HOLD_LAST_SECONDS

        self.detector = Detector(
            families=Config.APRILTAG_FAMILY,
            nthreads=4,
            quad_decimate=1.0,
            quad_sigma=0.0,
            refine_edges=1,
            decode_sharpening=0.25,
            debug=0,
        )

        self.buffer_len = Config.APRILTAG_BUFFER_LEN
        self.ema_alpha = Config.APRILTAG_EMA_ALPHA

        self.tag_smoothers = {}
        self.last_best = None
        self.last_best_time = 0.0
        self.last_location_text = 'No AprilTag detected yet.'
        self.last_announced_tag_id = None

    def _get_smoothers(self, tag_id):
        if tag_id not in self.tag_smoothers:
            self.tag_smoothers[tag_id] = {
                'range': SmoothValue(self.buffer_len, self.ema_alpha),
                'z': SmoothValue(self.buffer_len, self.ema_alpha),
                'x': SmoothValue(self.buffer_len, self.ema_alpha),
                'y': SmoothValue(self.buffer_len, self.ema_alpha),
                'yaw': SmoothValue(self.buffer_len, self.ema_alpha),
                'pitch': SmoothValue(self.buffer_len, self.ema_alpha),
                'roll': SmoothValue(self.buffer_len, self.ema_alpha),
            }
        return self.tag_smoothers[tag_id]

    def _camera_params_from_frame(self, width, height):
        fx = (width / 2.0) / math.tan(math.radians(self.fov_deg) / 2.0)
        fy = fx
        cx = width / 2.0
        cy = height / 2.0
        return fx, fy, cx, cy

    @staticmethod
    def _rotmat_to_euler_zyx(R):
        yaw = math.atan2(R[1, 0], R[0, 0])
        sy = -R[2, 0]
        pitch = math.asin(max(-1.0, min(1.0, sy)))
        roll = math.atan2(R[2, 1], R[2, 2])
        return math.degrees(yaw), math.degrees(pitch), math.degrees(roll)

    def _estimate_pose(self, corners, camera_params):
        """Use decoded corners without invoking AprilTag's ambiguity solver.

        AprilTag corner order matches OpenCV IPPE_SQUARE's object point order.
        Keep only finite, forward-facing solutions with low reprojection error.
        Intrinsics remain the existing FOV estimate, not a camera calibration.
        """
        corners = np.asarray(corners, dtype=np.float64).reshape(4, 2)
        if not np.isfinite(corners).all() or abs(cv2.contourArea(corners.astype(np.float32))) < 4:
            return None
        fx, fy, cx, cy = camera_params
        K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]], dtype=np.float64)
        h = self.tag_size_m / 2
        points = np.array([[-h, h, 0], [h, h, 0], [h, -h, 0], [-h, -h, 0]], dtype=np.float64)
        solutions = []
        try:
            result = cv2.solvePnPGeneric(points, corners, K, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if result[0]:
                solutions.extend(zip(result[1], result[2]))
        except cv2.error:
            pass
        # Planar iterative initialization also handles frontal IPPE degeneracies.
        try:
            ok, rvec, tvec = cv2.solvePnP(points, corners, K, None, flags=cv2.SOLVEPNP_ITERATIVE)
            if ok:
                solutions.append((rvec, tvec))
        except cv2.error:
            pass
        valid = []
        for rvec, tvec in solutions:
            if not np.isfinite(rvec).all() or not np.isfinite(tvec).all():
                continue
            R = cv2.Rodrigues(rvec)[0]
            t = tvec.reshape(3)
            if np.any((points @ R.T + t)[:, 2] <= 0):
                continue
            projected = cv2.projectPoints(points, rvec, tvec, K, None)[0].reshape(4, 2)
            error = float(np.sqrt(np.mean(np.sum((projected - corners) ** 2, axis=1))))
            if error <= 3.0:
                valid.append((error, R, t))
        if not valid:
            return None
        _, R, t = min(valid, key=lambda item: item[0])
        return R, t

    def _decode_upload(self, uploaded_file):
        file_bytes = np.frombuffer(uploaded_file.read(), np.uint8)
        if file_bytes.size == 0:
            return None
        frame = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
        return frame

    def _best_candidate(self, candidates):
        if not candidates:
            return None
        candidates.sort(key=lambda item: item['score'], reverse=True)
        return candidates[0]

    def _build_location_text(self, best):
        tag_meta = self.tag_map.get(best['tag_id'])
        if tag_meta:
            return tag_meta.get('location') or tag_meta.get('hall_x_m') or tag_meta.get('name') or f"Tag {best['tag_id']}"
        return f"Tag {best['tag_id']}"

    def _build_narration_text(self, best):
        tag_meta = self.tag_map.get(best['tag_id'])
        if not tag_meta:
            return f"April tag {best['tag_id']} detected."

        mapped_place = tag_meta.get('location') or tag_meta.get('hall_x_m') or tag_meta.get('name')
        return f"{mapped_place}"

    def get_location(self):
        return self.last_location_text

    def detect_from_upload(self, uploaded_file):
        try:
            frame = self._decode_upload(uploaded_file)
            if frame is None:
                return {'error': 'Invalid image frame'}, 400

            h, w = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            camera_params = self._camera_params_from_frame(w, h)

            detections = self.detector.detect(
                gray,
                estimate_tag_pose=False,
                camera_params=camera_params,
                tag_size=self.tag_size_m,
            )

            candidates = []

            for det in detections:
                if det.hamming > self.max_hamming:
                    continue
                if det.decision_margin < self.min_decision_margin:
                    continue

                tag_id = int(det.tag_id)
                try:
                    pose = self._estimate_pose(det.corners, camera_params)
                except (cv2.error, ValueError, TypeError):
                    pose = None
                if pose is None:
                    # An uncertain distance must not erase a confidently decoded ID.
                    candidates.append(dict(tag_id=tag_id, range_m=None, z_forward_m=None,
                        x_lateral_m=None, y_vertical_m=None, yaw_deg=None,
                        pitch_deg=None, roll_deg=None, decision_margin=float(det.decision_margin),
                        score=float(det.decision_margin), pose_valid=False))
                    continue
                R, t = pose

                x = float(t[0])
                y = float(t[1])
                z = float(t[2])
                range_m = float(np.linalg.norm(t))

                if z <= 0 or range_m > self.max_range_m:
                    continue

                yaw_d, pitch_d, roll_d = self._rotmat_to_euler_zyx(R)

                s = self._get_smoothers(tag_id)
                range_s = s['range'].update(range_m)
                z_s = s['z'].update(z)
                x_s = s['x'].update(x)
                y_s = s['y'].update(y)
                yaw_s = s['yaw'].update(yaw_d)
                pitch_s = s['pitch'].update(pitch_d)
                roll_s = s['roll'].update(roll_d)

                score = float(det.decision_margin) - 5.0 * z_s

                candidates.append({
                    'pose_valid': True,
                    'tag_id': tag_id,
                    'range_m': range_s,
                    'z_forward_m': z_s,
                    'x_lateral_m': x_s,
                    'y_vertical_m': y_s,
                    'yaw_deg': yaw_s,
                    'pitch_deg': pitch_s,
                    'roll_deg': roll_s,
                    'decision_margin': float(det.decision_margin),
                    'score': score,
                })

            status = 'NO_TAG'
            best = None
            now = time.time()

            if candidates:
                best = self._best_candidate(candidates)
                self.last_best = best
                self.last_best_time = now
                status = 'VISIBLE'
            elif self.last_best is not None and (now - self.last_best_time) <= self.hold_last_seconds:
                best = self.last_best
                status = 'HOLD'

            if best is None:
                self.last_location_text = 'No AprilTag detected yet.'
                self.last_announced_tag_id = None
                return {
                    'status': status,
                    'location_text': self.last_location_text,
                    'visible_tags': len(candidates),
                    'best_tag_id': None,
                    'anchor_name': None,
                    'hall_x_m': None,
                    'range_m': None,
                    'z_forward_m': None,
                    'x_lateral_m': None,
                    'y_vertical_m': None,
                    'yaw_deg': None,
                    'pitch_deg': None,
                    'roll_deg': None,
                    'decision_margin': None,
                    'should_announce': False,
                    'narration_text': None,
                }, 200

            tag_meta = self.tag_map.get(best['tag_id'], {})
            anchor_name = tag_meta.get('name')
            hall_x_m = tag_meta.get('hall_x_m')
            self.last_location_text = self._build_location_text(best)

            should_announce = False
            narration_text = None

            if status == 'VISIBLE' and best['tag_id'] != self.last_announced_tag_id:
                should_announce = True
                narration_text = self._build_narration_text(best)
                self.last_announced_tag_id = best['tag_id']

            response = {
                'status': status,
                'location_text': self.last_location_text,
                'visible_tags': len(candidates),
                'best_tag_id': best['tag_id'],
                'pose_valid': best.get('pose_valid', False),
                'anchor_name': anchor_name,
                'hall_x_m': hall_x_m,
                'range_m': round(best['range_m'], 3) if best['range_m'] is not None else None,
                'z_forward_m': round(best['z_forward_m'], 3) if best['z_forward_m'] is not None else None,
                'x_lateral_m': round(best['x_lateral_m'], 3) if best['x_lateral_m'] is not None else None,
                'y_vertical_m': round(best['y_vertical_m'], 3) if best['y_vertical_m'] is not None else None,
                'yaw_deg': round(best['yaw_deg'], 2) if best['yaw_deg'] is not None else None,
                'pitch_deg': round(best['pitch_deg'], 2) if best['pitch_deg'] is not None else None,
                'roll_deg': round(best['roll_deg'], 2) if best['roll_deg'] is not None else None,
                'decision_margin': round(best['decision_margin'], 2),
                'should_announce': should_announce,
                'narration_text': narration_text,
            }
            return response, 200

        except Exception as exc:
            return {'error': f'AprilTag localization failed: {exc}'}, 500