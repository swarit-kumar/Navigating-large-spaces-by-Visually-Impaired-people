"""Camera-based wall detection for the indoor-navigation prototype.

The module deliberately combines two complementary cues:
1) Direct semantic wall/floor segmentation using SegFormer-B0 (ADE20K).
2) The professor-suggested heuristic: YOLO detections of objects that are
   commonly wall-mounted (currently clock and TV) are used as supporting
   evidence that a wall is present behind the object.

Only direct segmentation is allowed to generate a blocking-wall safety alert.
Object cues are exposed in the API/UI and boost confidence when they agree with
segmentation, but they do not by themselves claim that the walking path is
blocked. This keeps the heuristic demonstrable without making it the sole
safety signal.
"""

from __future__ import annotations

import base64
import time
from collections import deque
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import cv2
import numpy as np

from config import Config
from services.wall_feedback import WallFeedback


class WallDetectionService:
    """Detect walls from semantic segmentation and fuse wall-mounted cues."""

    def __init__(self):
        self.model = None
        self.processor = None
        self.device = "cpu"
        self.model_error: Optional[str] = None
        self.model_loaded = False
        self.wall_label_id: Optional[int] = None
        self.floor_label_id: Optional[int] = None

        self.feedback = WallFeedback()
        self.stage_timings = {}
        self._path_regions = {}
        self.history = deque(maxlen=max(1, Config.WALL_SMOOTH_WINDOW))
        self.last_alert_signature: Optional[str] = None
        self.last_alert_sent_at = 0.0

    # ------------------------------------------------------------------
    # Model loading / inference
    # ------------------------------------------------------------------
    def _model_source(self) -> str:
        local_dir = Path(Config.WALL_SEGFORMER_LOCAL_DIR)
        required = [local_dir / "config.json", local_dir / "preprocessor_config.json"]
        if local_dir.exists() and all(p.exists() for p in required):
            # A local model is used when it has already been downloaded with
            # scripts/download_wall_model.py. Otherwise Hugging Face downloads
            # it automatically on the first wall-detection request.
            has_weights = any(
                (local_dir / name).exists()
                for name in ("model.safetensors", "pytorch_model.bin")
            )
            if has_weights:
                return str(local_dir)
        return Config.WALL_SEGFORMER_MODEL

    def _load_model_if_needed(self) -> bool:
        if self.model_loaded:
            return True
        if self.model_error is not None:
            return False

        try:
            import torch
            from transformers import AutoImageProcessor, SegformerForSemanticSegmentation

            source = self._model_source()
            self.processor = AutoImageProcessor.from_pretrained(source, use_fast=False)
            self.model = SegformerForSemanticSegmentation.from_pretrained(source)
            self.model.eval()

            if torch.cuda.is_available() and Config.WALL_USE_CUDA:
                self.device = "cuda"
                self.model.to(self.device)
            else:
                self.device = "cpu"
                self.model.to(self.device)
                try:
                    torch.set_num_threads(max(1, Config.WALL_TORCH_THREADS))
                except Exception:
                    pass

            id2label = {
                int(k): str(v).strip().lower()
                for k, v in self.model.config.id2label.items()
            }
            self.wall_label_id = self._find_label_id(id2label, "wall")
            self.floor_label_id = self._find_label_id(id2label, "floor")

            if self.wall_label_id is None or self.floor_label_id is None:
                raise RuntimeError("ADE20K model does not expose wall/floor labels")

            self.model_loaded = True
            return True
        except Exception as exc:
            self.model_error = f"{type(exc).__name__}: {exc}"
            return False

    @staticmethod
    def _find_label_id(id2label: Dict[int, str], target: str) -> Optional[int]:
        for idx, label in id2label.items():
            first = label.split(",", 1)[0].strip()
            if first == target:
                return idx
        for idx, label in id2label.items():
            if target in label:
                return idx
        return None

    def _segment(self, frame: np.ndarray) -> np.ndarray:
        """Return an ADE20K class-id map at the original frame resolution."""
        import torch
        import torch.nn.functional as F

        started = time.perf_counter()
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        inputs = self.processor(
            images=rgb,
            return_tensors="pt",
            size={
                "height": Config.WALL_SEGMENTATION_SIZE,
                "width": Config.WALL_SEGMENTATION_SIZE,
            },
        )
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        if self.device == 'cuda':
            torch.cuda.synchronize()
        preprocessed = time.perf_counter()
        with torch.inference_mode():
            logits = self.model(**inputs).logits
            if self.device == 'cuda':
                torch.cuda.synchronize()
            inferred = time.perf_counter()
            logits = F.interpolate(
                logits,
                size=frame.shape[:2],
                mode="bilinear",
                align_corners=False,
            )
            segmentation = logits.argmax(dim=1)[0].detach().cpu().numpy().astype(np.uint8)
        finished = time.perf_counter()
        self.stage_timings = {
            'preprocess_ms': round((preprocessed - started) * 1000, 1),
            'model_ms': round((inferred - preprocessed) * 1000, 1),
            'resize_argmax_ms': round((finished - inferred) * 1000, 1),
        }
        return segmentation

    # ------------------------------------------------------------------
    # Geometry / decision logic
    # ------------------------------------------------------------------
    @staticmethod
    def _cleanup_mask(mask: np.ndarray) -> np.ndarray:
        mask_u8 = (mask.astype(np.uint8) * 255)
        kernel = np.ones((5, 5), np.uint8)
        mask_u8 = cv2.morphologyEx(mask_u8, cv2.MORPH_CLOSE, kernel, iterations=1)
        mask_u8 = cv2.morphologyEx(mask_u8, cv2.MORPH_OPEN, kernel, iterations=1)
        return mask_u8 > 0

    @staticmethod
    def _roi_ratio(mask: np.ndarray, x1: float, x2: float, y1: float, y2: float) -> float:
        h, w = mask.shape[:2]
        xa, xb = int(w * x1), int(w * x2)
        ya, yb = int(h * y1), int(h * y2)
        roi = mask[max(0, ya):max(ya + 1, yb), max(0, xa):max(xa + 1, xb)]
        return float(np.mean(roi)) if roi.size else 0.0

    @staticmethod
    def _central_wall_boundary(wall_mask: np.ndarray, floor_mask: np.ndarray) -> Tuple[float, float]:
        """Estimate where a center wall meets the floor.

        Returns (boundary_y_ratio, supported_column_ratio). A genuine wall at
        the end of a corridor usually spans many center columns and reaches
        farther down the image than the normal converging side walls.
        """
        h, w = wall_mask.shape[:2]
        x_start = int(w * Config.WALL_CENTER_X1)
        x_end = int(w * Config.WALL_CENTER_X2)
        y_min = int(h * 0.12)
        y_max = int(h * 0.90)

        boundaries: List[int] = []
        possible_cols = max(1, x_end - x_start)

        for x in range(x_start, x_end):
            ys = np.flatnonzero(wall_mask[y_min:y_max, x])
            if ys.size == 0:
                continue
            yb = int(ys[-1] + y_min)

            # Require at least a little floor below the candidate boundary.
            # This suppresses ceiling/background wall fragments and makes the
            # measurement represent the floor-wall contact more closely.
            below_start = min(h - 1, yb + 2)
            below_end = min(h, yb + max(8, int(h * 0.12)))
            if below_end <= below_start:
                continue
            floor_below = float(np.mean(floor_mask[below_start:below_end, x]))
            if floor_below >= 0.08 or yb >= int(h * 0.72):
                boundaries.append(yb)

        if not boundaries:
            return 0.0, 0.0

        # The median is robust to chairs/people briefly occluding a subset of
        # columns and to small segmentation speckles.
        boundary_ratio = float(np.median(boundaries) / max(1, h - 1))
        column_ratio = float(len(boundaries) / possible_cols)
        return boundary_ratio, column_ratio

    def _floor_path_metrics(self, wall_mask, floor_mask):
        """Visible floor connected to a bottom-centre seed, inside a trapezoid.

        These are image-space measurements for a forward-facing camera. No
        metric clearance, depth or route alignment is inferred from them.
        """
        h, w = wall_mask.shape
        key = (h, w, Config.WALL_PATH_TOP_Y, Config.WALL_PATH_TOP_HALF_WIDTH,
               Config.WALL_PATH_BOTTOM_HALF_WIDTH)
        if key not in self._path_regions:
            ys, xs = np.ogrid[:h, :w]
            yn = ys / max(1, h - 1)
            xn = xs / max(1, w - 1)
            fraction = np.clip((yn - Config.WALL_PATH_TOP_Y) / max(.01, .96 - Config.WALL_PATH_TOP_Y), 0, 1)
            half = Config.WALL_PATH_TOP_HALF_WIDTH + fraction * (Config.WALL_PATH_BOTTOM_HALF_WIDTH - Config.WALL_PATH_TOP_HALF_WIDTH)
            region = (yn >= Config.WALL_PATH_TOP_Y) & (yn <= .96) & (np.abs(xn - .5) <= half)
            near = region & (yn >= .80)
            self._path_regions = {key: (region, near)}
        region, near = self._path_regions[key]
        _, labels = cv2.connectedComponents(floor_mask.astype(np.uint8), connectivity=8)
        seed = labels[int(h * .88):max(int(h * .88) + 1, int(h * .98)), int(w * .35):max(int(w * .35) + 1, int(w * .65))]
        ids, counts = np.unique(seed[seed > 0], return_counts=True)
        connected = np.zeros_like(floor_mask)
        if ids.size and int(counts.max()) >= max(4, int(seed.size * .02)):
            connected = labels == ids[int(np.argmax(counts))]
        connected_ratio = float(np.mean(connected[region])) if np.any(region) else 0.0
        near_floor = float(np.mean(connected[near])) if np.any(near) else 0.0
        path_wall = float(np.mean(wall_mask[region])) if np.any(region) else 0.0
        return {
            'connected_floor_ratio': round(connected_ratio, 3),
            'near_connected_floor_ratio': round(near_floor, 3),
            'path_wall_ratio': round(path_wall, 3),
            'path_observable': bool(near_floor >= .20),
        }

    def _analyze_segmentation_map(
        self,
        segmentation: np.ndarray,
        wall_object_cues: Optional[Iterable[dict]] = None,
    ) -> dict:
        wall_mask = self._cleanup_mask(segmentation == self.wall_label_id)
        floor_mask = self._cleanup_mask(segmentation == self.floor_label_id)

        # STOP requires broad wall coverage, not just a narrow central patch.
        screen_wall_ratio = float(np.mean(wall_mask))
        stop_region_ratios = [self._roi_ratio(wall_mask, a, b, .10, .95)
                              for a, b in ((.0, .33), (.33, .67), (.67, 1.0))]
        full_view_wall = (screen_wall_ratio >= Config.WALL_STOP_SCREEN_RATIO
                         and min(stop_region_ratios) >= Config.WALL_STOP_REGION_RATIO)

        center_wall_ratio = self._roi_ratio(
            wall_mask,
            Config.WALL_CENTER_X1,
            Config.WALL_CENTER_X2,
            0.18,
            0.78,
        )
        center_lower_wall_ratio = self._roi_ratio(
            wall_mask,
            Config.WALL_CENTER_X1,
            Config.WALL_CENTER_X2,
            0.45,
            0.88,
        )
        center_floor_ratio = self._roi_ratio(
            floor_mask,
            Config.WALL_CENTER_X1,
            Config.WALL_CENTER_X2,
            0.50,
            0.96,
        )
        left_lower_wall_ratio = self._roi_ratio(wall_mask, 0.00, 0.36, 0.46, 0.94)
        right_lower_wall_ratio = self._roi_ratio(wall_mask, 0.64, 1.00, 0.46, 0.94)

        boundary_y_ratio, boundary_column_ratio = self._central_wall_boundary(wall_mask, floor_mask)

        # Wall-ahead score is intentionally geometric rather than raw pixel
        # percentage. Side corridor walls are normal; a blocking wall should
        # occupy the centre across many columns and extend lower in the frame.
        coverage_score = min(1.0, center_wall_ratio / 0.34)
        lower_score = min(1.0, center_lower_wall_ratio / 0.24)
        boundary_score = min(1.0, max(0.0, (boundary_y_ratio - 0.22) / 0.48))
        column_score = min(1.0, boundary_column_ratio / 0.72)
        wall_score = (
            0.28 * coverage_score
            + 0.24 * lower_score
            + 0.30 * boundary_score
            + 0.18 * column_score
        )

        path_metrics = self._floor_path_metrics(wall_mask, floor_mask)
        # Require wall in the perspective walking region, not absent floor alone.
        # A frame filled by a close wall can legitimately have no visible floor.
        ahead_geometry_valid = (
            center_wall_ratio >= Config.WALL_CENTER_MIN_RATIO
            and boundary_column_ratio >= Config.WALL_BOUNDARY_MIN_COLUMNS
            and boundary_y_ratio >= Config.WALL_BOUNDARY_MIN_Y
            and path_metrics['path_wall_ratio'] >= .10
            and (path_metrics['connected_floor_ratio'] < .75 or boundary_y_ratio >= .66)
        )
        wall_ahead_raw = (
            center_wall_ratio >= Config.WALL_CENTER_MIN_RATIO
            and boundary_column_ratio >= Config.WALL_BOUNDARY_MIN_COLUMNS
            and boundary_y_ratio >= Config.WALL_BOUNDARY_MIN_Y
            and ahead_geometry_valid
            and wall_score >= Config.WALL_AHEAD_SCORE_THRESHOLD
        )

        # Side proximity is only used when the wall reaches strongly into the
        # lower image. Normal distant corridor side walls should remain quiet.
        left_close = (left_lower_wall_ratio >= Config.WALL_SIDE_CLOSE_RATIO
                      and self._roi_ratio(wall_mask, .16, .42, .80, .98) >= .50)
        right_close = (right_lower_wall_ratio >= Config.WALL_SIDE_CLOSE_RATIO
                       and self._roi_ratio(wall_mask, .58, .84, .80, .98) >= .50)

        if wall_ahead_raw:
            direction = "CENTER"
            if boundary_y_ratio >= 0.66:
                proximity = "CLOSE"
            elif boundary_y_ratio >= 0.49:
                proximity = "MEDIUM"
            else:
                proximity = "FAR"
        elif left_close and not right_close:
            direction = "LEFT"
            proximity = "CLOSE"
        elif right_close and not left_close:
            direction = "RIGHT"
            proximity = "CLOSE"
        elif left_close and right_close:
            direction = "BOTH"
            proximity = "CLOSE"
        else:
            direction = ""
            proximity = "NONE"

        cues = list(wall_object_cues or [])
        object_support = bool(cues)
        agreeing_objects = [c for c in cues if c.get("direction") in {direction, "CENTER"}]
        fused_score = min(1.0, wall_score + (0.10 if agreeing_objects and direction else 0.0))

        return {
            **path_metrics,
            'screen_wall_ratio': round(screen_wall_ratio, 3),
            'stop_region_min_ratio': round(min(stop_region_ratios), 3),
            'full_view_wall': bool(full_view_wall),
            "ahead_geometry_valid": bool(ahead_geometry_valid),
            "geometry_score": float(wall_score),
            "wall_ahead_raw": bool(wall_ahead_raw),
            "direction_raw": direction,
            "proximity_raw": proximity,
            "wall_score_raw": round(float(fused_score), 3),
            "center_wall_ratio": round(center_wall_ratio, 3),
            "center_lower_wall_ratio": round(center_lower_wall_ratio, 3),
            "center_floor_ratio": round(center_floor_ratio, 3),
            "left_lower_wall_ratio": round(left_lower_wall_ratio, 3),
            "right_lower_wall_ratio": round(right_lower_wall_ratio, 3),
            "boundary_y_ratio": round(boundary_y_ratio, 3),
            "boundary_column_ratio": round(boundary_column_ratio, 3),
            "object_support": object_support,
            "wall_object_cues": cues,
            "wall_mask": wall_mask,
            "floor_mask": floor_mask,
        }

    def _smooth(self, current: dict) -> dict:
        return self.feedback.update(current)

    def reset_tracking(self):
        self.feedback.reset()
        self.history.clear()

    @staticmethod
    def _build_preview(frame: np.ndarray, wall_mask: np.ndarray, floor_mask: np.ndarray) -> Optional[str]:
        if not Config.WALL_RETURN_PREVIEW:
            return None
        try:
            h, w = frame.shape[:2]
            max_w = max(1, Config.WALL_PREVIEW_WIDTH)
            size = (min(w, max_w), max(1, round(h * min(w, max_w) / w)))
            # Resize display assets only. Full-resolution decision masks and
            # the logits interpolation/argmax order remain exactly unchanged.
            preview = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if w > max_w else frame.copy()
            wm = cv2.resize(wall_mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST).astype(bool)
            fm = cv2.resize(floor_mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST).astype(bool)
            overlay = preview.copy()
            overlay[wm] = (40, 40, 220)
            overlay[fm] = (40, 180, 40)
            preview = cv2.addWeighted(preview, .62, overlay, .38, 0)
            ph, pw = preview.shape[:2]
            points = np.array([
                [pw * (.5 - Config.WALL_PATH_TOP_HALF_WIDTH), ph * Config.WALL_PATH_TOP_Y],
                [pw * (.5 + Config.WALL_PATH_TOP_HALF_WIDTH), ph * Config.WALL_PATH_TOP_Y],
                [pw * (.5 + Config.WALL_PATH_BOTTOM_HALF_WIDTH), ph * .96],
                [pw * (.5 - Config.WALL_PATH_BOTTOM_HALF_WIDTH), ph * .96],
            ], dtype=np.int32)
            cv2.polylines(preview, [points], True, (255, 255, 255), 1)

            ok, encoded = cv2.imencode(".jpg", preview, [int(cv2.IMWRITE_JPEG_QUALITY), 68])
            if not ok:
                return None
            return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")
        except Exception:
            return None

    def _speech_decision(self, smoothed: dict) -> Tuple[bool, Optional[str]]:
        return self.feedback.speech(smoothed)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def analyze_frame(self, frame: np.ndarray, wall_object_cues: Optional[List[dict]] = None) -> dict:
        started = time.perf_counter()
        cues = list(wall_object_cues or [])

        if not Config.WALL_DETECTION_ENABLED:
            return self._unavailable_result(cues, "DISABLED", None, started)

        if not self._load_model_if_needed():
            return self._unavailable_result(cues, "MODEL_ERROR", self.model_error, started)

        try:
            segmentation = self._segment(frame)
            geometry_started = time.perf_counter()
            raw = self._analyze_segmentation_map(segmentation, cues)
            smooth = self._smooth(raw)
            should_speak, speech_text = self._speech_decision(smooth)
            preview_started = time.perf_counter()
            preview = self._build_preview(frame, raw.pop("wall_mask"), raw.pop("floor_mask"))

            self.stage_timings['geometry_feedback_ms'] = round((preview_started - geometry_started) * 1000, 1)
            self.stage_timings['preview_encode_ms'] = round((time.perf_counter() - preview_started) * 1000, 1)
            source = "SEGFORMER"
            if raw["object_support"]:
                source = "SEGFORMER + WALL-OBJECT CUE"

            return {
                "available": True,
                "feedback_state": smooth['feedback_state'],
                "decision_known": smooth['decision_known'],
                "pending_hazard": smooth['pending_hazard'],
                "priority": smooth['priority'],
                "device": self.device,
                "timings": dict(self.stage_timings),
                "model_state": "READY",
                "model_name": Config.WALL_SEGFORMER_MODEL,
                "source": source,
                "wall_detected": bool(smooth["wall_ahead"] or smooth.get("side_close") or raw["object_support"]),
                "wall_ahead": smooth["wall_ahead"],
                "side_close": bool(smooth.get("side_close")),
                "blocking_path": smooth["wall_ahead"],
                "direction": smooth["direction"],
                "proximity": smooth["proximity"],
                "wall_score": smooth["wall_score"],
                "object_inferred_wall": raw["object_support"],
                "wall_object_cues": raw["wall_object_cues"],
                "metrics": {
                    'screen_wall_ratio': raw['screen_wall_ratio'],
                    'stop_region_min_ratio': raw['stop_region_min_ratio'],
                    'full_view_wall': raw['full_view_wall'],
                    "connected_floor_ratio": raw['connected_floor_ratio'],
                    "near_connected_floor_ratio": raw['near_connected_floor_ratio'],
                    "path_wall_ratio": raw['path_wall_ratio'],
                    "path_observable": raw['path_observable'],
                    "center_wall_ratio": raw["center_wall_ratio"],
                    "center_lower_wall_ratio": raw["center_lower_wall_ratio"],
                    "center_floor_ratio": raw["center_floor_ratio"],
                    "boundary_y_ratio": raw["boundary_y_ratio"],
                    "boundary_column_ratio": raw["boundary_column_ratio"],
                    "left_lower_wall_ratio": raw["left_lower_wall_ratio"],
                    "right_lower_wall_ratio": raw["right_lower_wall_ratio"],
                },
                "should_speak": should_speak,
                "speech_text": speech_text,
                "preview_data_url": preview,
                "inference_ms": round((time.perf_counter() - started) * 1000, 1),
                "error": None,
            }
        except Exception as exc:
            # A transient inference problem should not bring down the whole
            # obstacle/localization demo. YOLO continues to function normally.
            return self._unavailable_result(
                cues,
                "INFERENCE_ERROR",
                f"{type(exc).__name__}: {exc}",
                started,
            )

    def _unavailable_result(self, cues, state, error, started):
        self.reset_tracking()
        return {
            "feedback_state": "UNKNOWN",
            "decision_known": False,
            "pending_hazard": False,
            "priority": 0,
            "device": self.device,
            "timings": {},
            "available": False,
            "model_state": state,
            "model_name": Config.WALL_SEGFORMER_MODEL,
            "source": "WALL-OBJECT CUE" if cues else "NONE",
            "wall_detected": bool(cues),
            "wall_ahead": False,
            "side_close": False,
            "blocking_path": False,
            "direction": cues[0].get("direction", "") if cues else "",
            "proximity": "UNKNOWN" if cues else "NONE",
            "wall_score": 0.0,
            "object_inferred_wall": bool(cues),
            "wall_object_cues": cues,
            "metrics": {},
            "should_speak": False,
            "speech_text": None,
            "preview_data_url": None,
            "inference_ms": round((time.perf_counter() - started) * 1000, 1),
            "error": error,
        }
