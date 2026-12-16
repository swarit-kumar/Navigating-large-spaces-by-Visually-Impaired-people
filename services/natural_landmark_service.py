"""The BTP2 ORB -> ratio test -> best-candidate RANSAC detector.

Reference descriptors are precomputed. Temporal state belongs to each browser;
the original AprilTag, obstacle and wall services are never modified here.
"""
from collections import deque
import time

import cv2
import numpy as np

from natural_landmark_config import NaturalConfig as C


class LandmarkState:
    def __init__(self):
        self.recent = deque(maxlen=C.CONFIRM_FRAMES)
        self.stable = None
        self.confirmed_at = 0.0
        self.current_area = None
        self.previous_area = None
        self.area_source = None
        self.location_at = 0.0
        self.location_warning = None
        self.tag_candidate = None
        self.tag_count = 0
        self.tag_confirmed = False
        self.tag_lock_until = 0.0
        self.recovery_candidate = None
        self.recovery_count = 0
        self.skipped_checkpoints = []
        self.arrived = False
        self.destination = None
        self.april = {}
        self.april_at = 0.0
        self.result = {}
        self.touched_at = time.monotonic()

    def stabilize(self, raw, now):
        if raw is None:
            self.recent.clear()
        else:
            self.recent.append(raw)
            if len(self.recent) == C.CONFIRM_FRAMES and all(x == raw for x in self.recent):
                self.stable = raw
                self.confirmed_at = now
        if raw is None and now - self.confirmed_at > C.HOLD_SECONDS:
            self.stable = None
        return self.stable


class NaturalLandmarkService:
    def __init__(self, landmark_dir=None):
        self.directory = landmark_dir or C.LANDMARK_DIR
        self.orb = cv2.ORB_create(nfeatures=C.ORB_FEATURES, scaleFactor=1.2, nlevels=6)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        self.references = []
        self.load_warnings = []
        self.reload_references()

    def reload_references(self):
        references, warnings = [], []
        self.directory.mkdir(parents=True, exist_ok=True)
        for folder in sorted(self.directory.iterdir()):
            if not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                    continue
                # imdecode supports Windows paths containing non-ASCII characters.
                try:
                    raw = path.read_bytes()
                    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE) if raw else None
                except (OSError, cv2.error):
                    image = None
                if image is None:
                    warnings.append(f"Cannot read {folder.name}/{path.name}.")
                    continue
                if image.shape[1] > C.FRAME_WIDTH:
                    scale = C.FRAME_WIDTH / image.shape[1]
                    image = cv2.resize(image, None, fx=scale, fy=scale)
                kp, des = self.orb.detectAndCompute(image, None)
                if des is None or len(kp) < C.MIN_GOOD_MATCHES:
                    warnings.append(f"Too few features in {folder.name}/{path.name}.")
                    continue
                references.append({"landmark": folder.name, "filename": path.name,
                                   "kp": kp, "des": des})
        self.references, self.load_warnings = references, warnings
        return len(references)

    def detect(self, frame, state):
        best, good = None, []
        raw, inliers, ratio = None, 0, 0.0
        ambiguous = False
        if self.references:
            scale = C.FRAME_WIDTH / frame.shape[1]
            small = frame if scale == 1 else cv2.resize(frame, (C.FRAME_WIDTH, max(1, round(frame.shape[0] * scale))))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            kp, des = self.orb.detectAndCompute(gray, None)
            if des is not None and len(des) >= 2:
                # Verify several candidates: a repetitive wall must not hide a
                # geometrically valid alternative. Reject ambiguous area matches.
                candidates = []
                for ref in self.references:
                    pairs = self.matcher.knnMatch(ref["des"], des, k=2)
                    matches = [p[0] for p in pairs if len(p) == 2
                               and p[0].distance < C.RATIO_THRESHOLD * p[1].distance]
                    # Unique frame features avoid inflated evidence counts.
                    unique = {}
                    for m in sorted(matches, key=lambda m: m.distance):
                        unique.setdefault(m.trainIdx, m)
                    matches = list(unique.values())
                    if len(matches) >= C.MIN_GOOD_MATCHES:
                        candidates.append((ref, matches))
                candidates.sort(key=lambda pair: len(pair[1]), reverse=True)
                verified = []
                # Multiple photos of one view must not crowd out other locations.
                selected, per_group = [], {}
                for ref, matches in candidates:
                    group = ref['landmark']
                    if per_group.get(group, 0) < 2:
                        selected.append((ref, matches))
                        per_group[group] = per_group.get(group, 0) + 1
                    if len(selected) >= 12:
                        break
                for ref, matches in selected:
                    source = np.float32([ref["kp"][m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
                    target = np.float32([kp[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
                    H, mask = cv2.findHomography(source, target, cv2.RANSAC, 4.0)
                    if H is None or mask is None:
                        continue
                    count = int(mask.sum())
                    fraction = count / len(matches)
                    if count >= C.MIN_INLIERS and fraction >= C.MIN_INLIER_RATIO:
                        verified.append((count, fraction, ref, matches))
                verified.sort(key=lambda item: (item[0], item[1]), reverse=True)
                if verified:
                    inliers, ratio, best, good = verified[0]
                    competitors = [v for v in verified[1:] if v[2]["landmark"] != best["landmark"]]
                    if not competitors or competitors[0][0] < inliers * 0.85:
                        raw = best["landmark"]
                    else:
                        ambiguous = True
        now = time.monotonic()
        stable = state.stabilize(raw, now)
        confirmed = bool(raw and raw == stable and len(state.recent) == C.CONFIRM_FRAMES
                         and all(item == raw for item in state.recent))
        return {"raw_landmark": raw, "stable_landmark": stable,
                "matches": len(good), "inliers": inliers, "inlier_ratio": round(ratio, 3),
                "reference_image": best["filename"] if raw else None,
                "reference_count": len(self.references),
                "hint": "Similar views match different places or directions. Show a distinctive feature or AprilTag." if ambiguous else "",
                "confirmed_this_frame": confirmed,
                "status": "NO_REFERENCES" if not self.references else
                          "CONFIRMED" if confirmed else
                          "CONFIRMING" if raw else "AMBIGUOUS" if ambiguous else "NO_LANDMARK"}
