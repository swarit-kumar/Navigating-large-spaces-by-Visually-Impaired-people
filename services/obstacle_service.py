import time
import threading
from collections import deque
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

from config import Config
from utils.constants import USEFUL_CLASSES, WALL_MOUNTED_CLASS_IDS, WALL_MOUNTED_CLASS_NAMES
from utils.helpers import majority_vote
from services.wall_service import WallDetectionService


class ObstacleDetectionService:
    def __init__(self):
        self._request_lock = threading.Lock()
        self._stream_id = None
        self.useful_classes = USEFUL_CLASSES
        self.wall_mounted_class_ids = WALL_MOUNTED_CLASS_IDS
        self.wall_mounted_class_names = WALL_MOUNTED_CLASS_NAMES
        self.inference_classes = sorted(set(self.useful_classes + self.wall_mounted_class_ids))
        self.wall_service = WallDetectionService()
        self.smooth_window = Config.SMOOTH_WINDOW
        self.history = deque(maxlen=self.smooth_window)

        self.last_status_text = 'Scanning...'
        self.last_alert_sent_at = 0.0
        self.last_alert_signature = None
        self.last_spoken_text = None

        self.clear_streak = 0
        self.clear_started_at = None
        self.clear_announced = False

        self.model = self._load_model(Config.MODEL_PATH, Config.MODEL_NAME)

        # Speech timing
        self.min_speech_gap_sec = 1.5

        # Filtering / robustness tuning
        self.class_conf_thresholds = {
            'person': 0.40,
            'chair': 0.50,
            'bottle': 0.55,
            'cup': 0.58,
            'handbag': 0.52,
            'backpack': 0.50,
            'suitcase': 0.50,
            'tv': 0.55,
            'laptop': 0.55,
            'bench': 0.55,
        }

        self.class_priority = {
            'person': 1.25,
            'chair': 1.00,
            'bench': 1.00,
            'suitcase': 1.05,
            'backpack': 0.95,
            'handbag': 0.90,
            'bottle': 0.80,
            'cup': 0.75,
            'tv': 0.70,
            'laptop': 0.65,
        }

        self.min_area_ratio = 0.0045
        self.person_min_area_ratio = 0.006
        self.edge_margin_ratio = 0.04

        self.central_danger_ratio = 0.10
        self.central_medium_ratio = 0.045
        self.side_high_ratio = 0.14
        self.side_medium_ratio = 0.065

        self.max_objects_to_return = 8

        # Separate thresholds for the professor-suggested wall-mounted-object
        # heuristic. These detections are deliberately more permissive than
        # navigation obstacles because clocks can be small and distant.
        self.wall_object_conf_thresholds = {
            'clock': 0.35,
            'tv': 0.45,
        }
        self.wall_object_min_area_ratio = 0.0005

    def _load_model(self, configured_model_path, configured_model_name):
        model_path = Path(configured_model_path)
        if model_path.exists():
            return YOLO(str(model_path))
        return YOLO(configured_model_name)

    def get_direction(self, cx, width):
        if cx < width / 3:
            return 'LEFT'
        elif cx < 2 * width / 3:
            return 'CENTER'
        return 'RIGHT'

    def get_risk(self, area_ratio, direction):
        if direction == 'CENTER':
            if area_ratio >= self.central_danger_ratio:
                return 'HIGH'
            if area_ratio >= self.central_medium_ratio:
                return 'MEDIUM'
            return 'LOW'

        if area_ratio >= self.side_high_ratio:
            return 'HIGH'
        if area_ratio >= self.side_medium_ratio:
            return 'MEDIUM'
        return 'LOW'

    def get_action(self, direction, risk, crowd_level='CLEAR'):
        if risk == 'HIGH' and direction == 'CENTER':
            return 'STOP'
        elif risk == 'HIGH' and direction == 'LEFT':
            return 'MOVE RIGHT'
        elif risk == 'HIGH' and direction == 'RIGHT':
            return 'MOVE LEFT'
        elif risk == 'MEDIUM' and direction == 'CENTER':
            return 'SLOW DOWN'
        elif crowd_level in {'MULTIPLE_PEOPLE', 'CROWDED'}:
            return 'MOVE SLOWLY'
        return 'CLEAR'

    def smooth_decision(self, history_items):
        if not history_items:
            return None

        direction = majority_vote([h['direction'] for h in history_items], default='CENTER')

        risk_order = {'LOW': 0, 'MEDIUM': 1, 'HIGH': 2}
        risk = max([h['risk'] for h in history_items], key=lambda r: risk_order[r])

        obj_type = majority_vote([h['type'] for h in history_items], default=history_items[-1]['type'])
        avg_conf = sum([h['confidence'] for h in history_items]) / len(history_items)
        avg_area = sum([h['area_ratio'] for h in history_items]) / len(history_items)

        person_count = round(sum(h.get('person_count', 0) for h in history_items) / len(history_items))
        crowd_level = majority_vote(
            [h.get('crowd_level', 'CLEAR') for h in history_items],
            default='CLEAR'
        )

        obstacle_count = round(sum(h.get('obstacle_count', 0) for h in history_items) / len(history_items))
        occupied_regions = sorted({region for h in history_items for region in h.get('occupied_regions', [])})
        scene_state = majority_vote(
            [h.get('scene_state', 'SINGLE_OBSTACLE') for h in history_items],
            default='SINGLE_OBSTACLE'
        )

        scene_objects = history_items[-1].get('scene_objects', [])

        action = 'STOP' if scene_state in {'DUAL_OBSTACLE', 'MULTI_OBSTACLE'} else self.get_action(
            direction, risk, crowd_level
        )

        return {
            'type': obj_type,
            'direction': direction,
            'risk': risk,
            'action': action,
            'confidence': round(avg_conf, 2),
            'area_ratio': round(avg_area, 4),
            'person_count': person_count,
            'crowd_level': crowd_level,
            'obstacle_count': obstacle_count,
            'occupied_regions': occupied_regions,
            'scene_state': scene_state,
            'scene_objects': scene_objects,
        }

    def _passes_filters(self, label_name, conf, area_ratio, x1, x2, frame_width):
        threshold = self.class_conf_thresholds.get(label_name, 0.50)
        if conf < threshold:
            return False

        min_area = self.person_min_area_ratio if label_name == 'person' else self.min_area_ratio
        if area_ratio < min_area:
            return False

        margin = frame_width * self.edge_margin_ratio
        touches_edge = x1 <= margin or x2 >= (frame_width - margin)
        if touches_edge and area_ratio < (min_area * 2.0):
            return False

        return True

    def _compute_crowd_level(self, person_count):
        if person_count <= 0:
            return 'CLEAR'
        if person_count == 1:
            return 'SINGLE_PERSON'
        if person_count <= 3:
            return 'MULTIPLE_PEOPLE'
        return 'CROWDED'

    def _build_priority_score(self, label_name, conf, area_ratio, direction, center_distance_norm, person_count):
        class_weight = self.class_priority.get(label_name, 0.85)
        direction_weight = 1.30 if direction == 'CENTER' else 1.00
        center_bonus = max(0.0, 1.0 - center_distance_norm)
        crowd_bonus = 0.08 if label_name == 'person' and person_count >= 2 else 0.0

        return (
            area_ratio * 4.5
            + conf * 1.2
            + class_weight
            + direction_weight
            + center_bonus
            + crowd_bonus
        )

    def _describe_scene_objects(self, candidate_objects):
        if not candidate_objects:
            return []

        by_direction = {}
        for obj in sorted(
            candidate_objects,
            key=lambda o: (o['area_ratio'], o['confidence']),
            reverse=True,
        ):
            by_direction.setdefault(obj['direction'], obj)

        ordered = []
        for direction in ['LEFT', 'CENTER', 'RIGHT']:
            if direction in by_direction:
                ordered.append({
                    'type': by_direction[direction]['type'],
                    'direction': direction,
                    'risk': by_direction[direction]['risk'],
                })
        return ordered

    def analyze_frame(self, frame):
        h, w = frame.shape[:2]
        frame_area = h * w

        result = self.model.predict(
            frame,
            imgsz=Config.DETECTION_IMG_SIZE,
            conf=min(Config.DETECTION_CONF, 0.35),
            classes=self.inference_classes,
            verbose=False,
        )[0]

        candidate_objects = []
        wall_object_cues = []
        filtered_person_count = 0

        for box in result.boxes:
            conf = float(box.conf[0])
            obj_class = int(box.cls[0])
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            label_name = result.names[obj_class]

            bw = max(1, x2 - x1)
            bh = max(1, y2 - y1)
            box_area = bw * bh
            area_ratio = box_area / frame_area

            cx = (x1 + x2) / 2
            cy = (y1 + y2) / 2
            direction = self.get_direction(cx, w)

            # Professor-suggested approach: a clock/TV is evidence that a wall
            # may exist behind it. Keep this cue separate from obstacle logic so
            # a small clock is not announced as a walking obstacle.
            if label_name in self.wall_mounted_class_names:
                wall_threshold = self.wall_object_conf_thresholds.get(label_name, 0.40)
                plausible_height = (cy / max(1, h)) <= (0.82 if label_name == 'tv' else 0.90)
                if (
                    conf >= wall_threshold
                    and area_ratio >= self.wall_object_min_area_ratio
                    and plausible_height
                ):
                    wall_object_cues.append({
                        'type': label_name,
                        'direction': direction,
                        'confidence': round(conf, 2),
                        'area_ratio': round(area_ratio, 4),
                        'bbox': [x1, y1, x2, y2],
                        'reason': f'{label_name} can be wall-mounted',
                    })

            # Classes used only for wall evidence (for example clock) should
            # not enter the existing obstacle announcement pipeline.
            if obj_class not in self.useful_classes:
                continue

            if not self._passes_filters(label_name, conf, area_ratio, x1, x2, w):
                continue

            if label_name == 'person':
                filtered_person_count += 1

            risk = self.get_risk(area_ratio, direction)
            center_distance_norm = abs(cx - w / 2) / max(1, (w / 2))

            candidate_objects.append({
                'type': label_name,
                'direction': direction,
                'risk': risk,
                'confidence': round(conf, 2),
                'area_ratio': round(area_ratio, 4),
                'bbox': [x1, y1, x2, y2],
                'center_distance_norm': round(center_distance_norm, 4),
                'center_x': round(cx, 1),
                'center_y': round(cy, 1),
            })

        crowd_level = self._compute_crowd_level(filtered_person_count)
        scene_objects = self._describe_scene_objects(candidate_objects)
        occupied_regions = [obj['direction'] for obj in scene_objects]
        obstacle_count = len(scene_objects)

        if obstacle_count > 2:
            scene_state = 'MULTI_OBSTACLE'
        elif obstacle_count == 2:
            scene_state = 'DUAL_OBSTACLE'
        elif obstacle_count == 1:
            scene_state = 'SINGLE_OBSTACLE'
        else:
            scene_state = 'CLEAR'

        best_obstacle = None
        for obj in candidate_objects:
            priority_score = self._build_priority_score(
                obj['type'],
                obj['confidence'],
                obj['area_ratio'],
                obj['direction'],
                obj['center_distance_norm'],
                filtered_person_count,
            )

            if best_obstacle is None or priority_score > best_obstacle['priority_score']:
                best_obstacle = {
                    'type': obj['type'],
                    'direction': obj['direction'],
                    'risk': obj['risk'],
                    'confidence': obj['confidence'],
                    'area_ratio': obj['area_ratio'],
                    'person_count': filtered_person_count,
                    'crowd_level': crowd_level,
                    'priority_score': round(priority_score, 4),
                    'obstacle_count': obstacle_count,
                    'occupied_regions': occupied_regions,
                    'scene_state': scene_state,
                    'scene_objects': scene_objects,
                }

        sorted_objects = sorted(
            candidate_objects,
            key=lambda obj: self._build_priority_score(
                obj['type'],
                obj['confidence'],
                obj['area_ratio'],
                obj['direction'],
                obj['center_distance_norm'],
                filtered_person_count,
            ),
            reverse=True,
        )[: self.max_objects_to_return]

        return best_obstacle, sorted_objects, filtered_person_count, crowd_level, wall_object_cues

    def build_alert_text(self, smoothed):
        if smoothed is None:
            return 'Clear.'

        crowd_level = smoothed.get('crowd_level', 'CLEAR')
        scene_state = smoothed.get('scene_state', 'SINGLE_OBSTACLE')
        scene_objects = smoothed.get('scene_objects', [])
        obstacle_count = smoothed.get('obstacle_count', 0)

        object_types = [obj['type'] for obj in scene_objects]
        all_people = len(object_types) > 0 and all(obj_type == 'person' for obj_type in object_types)

        # Two occupied directions
        if scene_state == 'DUAL_OBSTACLE' and obstacle_count <= 2 and len(scene_objects) >= 2:
            parts = []
            for obj in scene_objects[:2]:
                obj_type = obj['type']
                direction = obj['direction'].lower()
                parts.append(f'{obj_type} {direction}')
            return ' and '.join(parts) + '.'

        # More than two occupied directions
        if scene_state == 'MULTI_OBSTACLE' or obstacle_count > 2:
            if all_people:
                return 'Multiple people ahead.'
            return 'Multiple obstacles ahead.'

        obj_type = smoothed.get('type', 'obstacle')
        direction = smoothed.get('direction', 'CENTER').lower()

        # Single obstacle
        if direction == 'center':
            if crowd_level in {'MULTIPLE_PEOPLE', 'CROWDED'}:
                return 'Multiple people ahead.'
            return f'{obj_type} ahead in the center.'

        if direction == 'left':
            return f'{obj_type} left. Move slightly right.'

        if direction == 'right':
            return f'{obj_type} right. Move slightly left.'

        return f'{obj_type} ahead in the center.'

    def decode_uploaded_frame(self, uploaded_file):
        file_bytes = np.frombuffer(uploaded_file.read(), np.uint8)
        if not file_bytes.size:
            return None
        frame = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
        return frame

    def detect_from_upload(self, uploaded_file, stream_id=None):
        # Shared prototype model/state: never run overlapping inference requests.
        if not self._request_lock.acquire(blocking=False):
            return {'error': 'Detection is busy; retry the newest frame.'}, 429
        try:
            if stream_id != self._stream_id:
                self._stream_id = stream_id
                self.wall_service.reset_tracking()
                self.history.clear()
                self.last_alert_signature = None
                self.last_spoken_text = None
                self.clear_started_at = None
                self.clear_announced = False
            return self._detect_from_upload(uploaded_file)
        finally:
            self._request_lock.release()

    def _detect_from_upload(self, uploaded_file):
        started_at = time.perf_counter()
        frame = self.decode_uploaded_frame(uploaded_file)
        if frame is None:
            return {'error': 'Invalid image frame'}, 400

        decoded_at = time.perf_counter()
        best, objects, person_count, crowd_level, wall_object_cues = self.analyze_frame(frame)
        yolo_done_at = time.perf_counter()

        # Run wall segmentation on the same decoded camera frame. This avoids
        # a second browser upload loop and lets YOLO object evidence be fused
        # with the direct SegFormer wall mask.
        wall_result = self.wall_service.analyze_frame(frame, wall_object_cues)
        wall_done_at = time.perf_counter()

        speech_text = None
        should_speak = False
        smoothed = None
        now = time.time()

        if best is not None:
            best['person_count'] = person_count
            best['crowd_level'] = crowd_level
            self.history.append(best)
            smoothed = self.smooth_decision(list(self.history))

            self.clear_streak = 0
            self.clear_started_at = None
            self.clear_announced = False

            self.last_status_text = (
                f"{smoothed['type']} | {smoothed['direction']} | {smoothed['risk']} | "
                f"{smoothed['action']} | obstacles={smoothed.get('obstacle_count', 0)} | "
                f"people={smoothed['person_count']} | {smoothed['crowd_level']}"
            )

            speech_candidate = self.build_alert_text(smoothed)
            # Existing side-step suggestions have no fused route-clearance proof.
            # While wall visibility is uncertain or hazardous, describe the
            # obstacle without directing the user into another region.
            if (not wall_result.get('decision_known') or wall_result.get('pending_hazard')
                    or wall_result.get('wall_ahead') or wall_result.get('side_close')):
                speech_candidate = speech_candidate.split('. Move slightly')[0].rstrip('.') + '.' 

            is_important = (
                smoothed['risk'] in {'MEDIUM', 'HIGH'}
                or smoothed.get('crowd_level') in {'MULTIPLE_PEOPLE', 'CROWDED'}
                or smoothed.get('scene_state') in {'DUAL_OBSTACLE', 'MULTI_OBSTACLE'}
            )

            # Use final speech text as signature so same meaning is not repeated
            alert_signature = speech_candidate

            signature_changed = alert_signature != self.last_alert_signature
            enough_gap = (now - self.last_alert_sent_at) >= self.min_speech_gap_sec

            if is_important and signature_changed and enough_gap:
                speech_text = speech_candidate
                should_speak = True
                self.last_alert_sent_at = now
                self.last_alert_signature = alert_signature
                self.last_spoken_text = speech_candidate

        else:
            self.clear_streak += 1

            if self.clear_started_at is None:
                self.clear_started_at = now

            self.last_status_text = 'Status: CLEAR | people=0 | CLEAR'

            # Speak clear only after scene remains clear for 1 second
            if (now - self.clear_started_at) >= 1.0:
                self.history.clear()
                smoothed = None
                self.last_alert_signature = None

                if not self.clear_announced and self.last_spoken_text != 'Clear.':
                    speech_text = 'Clear.'
                    should_speak = True
                    self.last_alert_sent_at = now
                    self.last_spoken_text = 'Clear.'
                    self.clear_announced = True

        wall_active = wall_result.get('wall_ahead') or wall_result.get('side_close')
        wall_uncertain = not wall_result.get('decision_known') or wall_result.get('pending_hazard')
        clear_was_suppressed = (wall_active or wall_uncertain) and speech_text == 'Clear.'
        speech_priority = 2 if should_speak and speech_text != 'Clear.' else 1
        urgent_obstacle = bool(smoothed and smoothed['direction'] == 'CENTER' and smoothed['risk'] == 'HIGH')
        if urgent_obstacle and speech_text and speech_text != 'Clear.':
            speech_text = 'Stop. ' + speech_text
            speech_priority = 3
        if clear_was_suppressed:
            if speech_text == 'Clear.':
                speech_text, should_speak = None, False
            self.clear_announced = False
            if self.last_spoken_text == 'Clear.':
                self.last_spoken_text = None
        # Preserve both V2 cue generators. The shared FIFO plays every emitted
        # message; a wall cue no longer replaces a simultaneous obstacle cue.
        speech_messages = []
        if should_speak and speech_text:
            speech_messages.append({'source': 'obstacle', 'text': speech_text})
        if wall_active and wall_result.get('should_speak') and wall_result.get('speech_text'):
            speech_messages.append({'source': 'wall', 'text': wall_result['speech_text']})
            speech_priority = max(speech_priority, wall_result.get('priority', 2))
        should_speak = bool(speech_messages)
        speech_text = ' '.join(m['text'] for m in speech_messages) or None
        if should_speak and speech_text:
            self.last_spoken_text = speech_text
        hazard_priority = max(wall_result.get('priority', 0),
                              3 if urgent_obstacle else 2 if smoothed else
                              2 if wall_uncertain else 0)
        finished_at = time.perf_counter()
        inference_ms = round((finished_at - started_at) * 1000, 1)
        timings = {
            'decode_ms': round((decoded_at - started_at) * 1000, 1),
            'yolo_ms': round((yolo_done_at - decoded_at) * 1000, 1),
            'wall_total_ms': round((wall_done_at - yolo_done_at) * 1000, 1),
            'decision_ms': round((finished_at - wall_done_at) * 1000, 1),
            **wall_result.get('timings', {}),
        }

        return {
            'timings': timings,
            'speech_priority': speech_priority,
            'hazard_priority': hazard_priority,
            'status_text': self.last_status_text,
            'best_obstacle': None if smoothed is None else smoothed,
            'all_objects': objects,
            'person_count': person_count,
            'crowd_level': crowd_level,
            'speech_messages': speech_messages,
            'speech_text': speech_text,
            'should_speak': should_speak,
            'inference_ms': inference_ms,
            'wall': wall_result,
        }, 200