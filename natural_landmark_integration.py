"""Additive Flask extension. Existing routes and service functions are untouched."""
import re
import threading
import time
import uuid

import cv2
import numpy as np
from flask import Blueprint, g, jsonify, request

from natural_landmark_config import NaturalConfig as C
from services.natural_landmark_service import LandmarkState, NaturalLandmarkService
from services.natural_navigation_service import NaturalNavigationService


def install_natural_landmarks(app, detector=None, navigation=None):
    if "natural_landmarks" in app.extensions:
        return
    lock = threading.RLock()
    detector = detector or NaturalLandmarkService()
    navigation = navigation or NaturalNavigationService()
    states = {}
    bp = Blueprint("natural_landmarks", __name__)

    def state_for_request():
        sid = request.cookies.get("btp_natural_session", "")
        if not re.fullmatch(r"[a-f0-9]{32}", sid):
            sid = uuid.uuid4().hex
            g.natural_session_cookie = sid
        now = time.monotonic()
        # Per-browser state avoids mixing landmark histories and destinations.
        for key in [k for k, s in states.items() if now - s.touched_at > C.SESSION_TTL_SECONDS]:
            states.pop(key, None)
        state = states.setdefault(sid, LandmarkState())
        state.touched_at = now
        return state

    def snapshot(state):
        natural = state.result or {"reference_count": len(detector.references), "status": "WAITING"}
        area = state.current_area
        fresh = time.monotonic() - state.location_at <= C.HOLD_SECONDS
        return {"natural": natural,
                "data_version": ({"layout_id": navigation.saved["layout_id"], "revision": navigation.saved["revision"]}
                                 if hasattr(navigation, "saved") else None),
                "hybrid": {"current_area": area, "area_label": navigation.label(area),
                           "area_source": state.area_source, "floor": navigation.areas.get(area, {}).get("floor"),
                           "area_is_last_known": bool(area and not fresh),
                           "exact_location": state.april.get("location_text") if state.april.get("status") == "VISIBLE" and time.monotonic() - state.april_at <= C.HOLD_SECONDS else None},
                "natural_navigation": navigation.update(state),
                "natural_map_overlay": navigation.graph_overlay(state)}

    def configuration():
        warnings = list(detector.load_warnings)
        if not detector.references:
            warnings.append("Add landmark photos in Record Path or Saved data. Mapped AprilTags also work without photos.")
        valid_refs = set(navigation.graph["views"]) if hasattr(navigation, "graph") else set(navigation.areas)
        unmapped = sorted({r["landmark"] for r in detector.references} - valid_refs)
        if unmapped:
            warnings.append("Reference folders missing from area map: " + ", ".join(unmapped))
        if not navigation.destinations:
            warnings.append("Voice destination area/tag mappings have not been configured.")
        return {"reference_count": len(detector.references), "warnings": warnings,
                "areas": navigation.areas, "tags": navigation.tags,
                "destinations": navigation.destinations}

    @bp.get("/navigation/search")
    def search_destinations():
        from navigation.destination_voice import search_voice, normalize_voice
        with lock:
            pool = navigation.catalog()
            query = request.args.get("q", "")
            if request.args.get("voice") == "1":
                results, kind = search_voice(query, pool)
            else:
                q = normalize_voice(query).replace(" ", "")
                results = [n for n in pool if q and any(q in normalize_voice(t).replace(" ", "") for t in [n["id"], n["label"], *n["aliases"]])]
                kind = "typed"
            return jsonify(success=True, results=results, match_kind=kind)

    @bp.get("/natural/status")
    def status():
        with lock:
            state = state_for_request()
            return jsonify({"success": True, **configuration(), **snapshot(state)})

    @bp.post("/natural/reload")
    def reload_configuration():
        with lock:
            try:
                navigation.reload()
                detector.reload_references()
                states.clear()
                return jsonify({"success": True, **configuration()})
            except (OSError, ValueError, TypeError) as exc:
                return jsonify({"success": False, "error": str(exc)}), 400

    @bp.post("/natural/reset")
    def reset_session():
        with lock:
            state = state_for_request()
            fresh = LandmarkState()
            state.__dict__.clear()
            state.__dict__.update(fresh.__dict__)
            state.stream_id = (request.get_json(silent=True) or {}).get("stream_id")
            return jsonify(success=True)

    @bp.route("/natural/destination", methods=["POST", "DELETE"])
    def destination():
        with lock:
            state = state_for_request()
            if request.method == "DELETE":
                state.destination = None
                state.arrived = False
            else:
                try:
                    body = request.get_json(silent=True)
                    if not isinstance(body, dict):
                        raise ValueError("Destination must be a JSON object.")
                    selected = navigation.select_destination(body)
                    state.destination = selected
                    state.skipped_checkpoints = []
                    state.arrived = False
                except (ValueError, TypeError) as exc:
                    return jsonify({"success": False, "error": str(exc)}), 400
            return jsonify({"success": True, **snapshot(state)})

    @app.after_request
    def add_natural_result(response):
        # /detect, wall checks, voice search, legacy route APIs and their fields
        # are not intercepted. Localize landmarks independently if tag processing fails.
        if request.path == "/localize" and request.method == "POST" and response.status_code in (200, 500):
            data = response.get_json(silent=True)
            upload = request.files.get("frame")
            if isinstance(data, dict) and upload is not None:
                try:
                    position = upload.stream.tell()
                    try:
                        upload.stream.seek(0)
                        frame = cv2.imdecode(np.frombuffer(upload.read(), np.uint8), cv2.IMREAD_COLOR)
                    finally:
                        upload.stream.seek(position)
                    if frame is not None:
                        if response.status_code == 500:
                            data = {"status": "ERROR", "best_tag_id": None,
                                    "tag_error": data.get("error", "AprilTag detection unavailable"),
                                    "should_announce": False}
                            response.status_code = 200
                        with lock:
                            state = state_for_request()
                            if hasattr(state, "stream_id") and request.form.get("stream_id") != state.stream_id:
                                response.status_code = 409
                                response.set_data(app.json.dumps({"success": False, "error": "Expired camera session."}))
                                return response
                            try:
                                state.result = detector.detect(frame, state)
                            except Exception as exc:
                                app.logger.warning("Landmark detection failed: %s", exc)
                                state.result = {"status": "ERROR", "error": str(exc), "reference_count": len(detector.references)}
                            state.april = dict(data)
                            state.april_at = time.monotonic()
                            navigation.observe(state, state.result, state.april)
                            tag = navigation.tags.get(str(data.get("best_tag_id")))
                            if tag and data.get("status") == "VISIBLE":
                                data["location_text"] = tag.get("location", tag.get("name"))
                                data["anchor_name"] = tag.get("name")
                                data["hall_x_m"] = None
                                if data.get("should_announce"):
                                    data["narration_text"] = data["location_text"]
                                state.april = dict(data)
                            data.update(snapshot(state))
                except Exception as exc:
                    app.logger.exception("Natural landmark extension failed")
                    data["natural"] = {"status": "ERROR", "error": str(exc),
                                       "reference_count": len(detector.references)}
                response.set_data(app.json.dumps(data))
        sid = getattr(g, "natural_session_cookie", None)
        if sid:
            response.set_cookie("btp_natural_session", sid, httponly=True,
                                samesite="Lax", secure=request.is_secure)
        return response

    app.register_blueprint(bp)
    app.extensions["natural_landmarks"] = {"detector": detector, "navigation": navigation,
                                            "states": states, "lock": lock}
