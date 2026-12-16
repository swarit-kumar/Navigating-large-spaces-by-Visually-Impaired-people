"""Routing through a saved graph; tag IDs never encode ordering or direction."""
import heapq
import time

import cv2
import numpy as np

from services.natural_landmark_service import NaturalLandmarkService
from natural_landmark_config import NaturalConfig as C
from services.route_store import bearing


def turn_between(current, target):
    delta = (target - current + 180) % 360 - 180
    if abs(delta) >= 150:
        return "back", "Turn around"
    if delta > 30:
        return "right", "Turn right"
    if delta < -30:
        return "left", "Turn left"
    return "forward", "Continue forward"


class DatabaseLandmarks(NaturalLandmarkService):
    def __init__(self, store):
        self.store = store
        self.orb = cv2.ORB_create(nfeatures=800, scaleFactor=1.2, nlevels=6)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        self.reload_references()

    def reload_references(self):
        refs, warnings = [], []
        views = self.store.snapshot()['graph']['views']
        groups = {}
        for key, raw in self.store.photos():
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
            if image is None:
                warnings.append(f"Unreadable reference {key}.")
                continue
            if image.shape[1] != C.FRAME_WIDTH:
                image = cv2.resize(image, (C.FRAME_WIDTH, max(1, round(image.shape[0] * C.FRAME_WIDTH / image.shape[1]))))
            kp, des = self.orb.detectAndCompute(image, None)
            if des is None or len(kp) < 10:
                warnings.append(f"Too few features in reference {key}.")
                continue
            view = views[key]
            canonical = groups.setdefault((view['node'], view['heading']), key)
            refs.append({"landmark": canonical, "filename": key + ".jpg", "kp": kp, "des": des})
        self.references, self.load_warnings = refs, warnings
        return len(refs)


class RecordedNavigation:
    def __init__(self, store):
        self.store = store
        self.reload()

    def reload(self):
        self.saved = self.store.snapshot()
        self.graph = self.saved["graph"]
        self.data = self.graph
        self.areas = {k: {"label": n["label"], "floor": "single", "neighbors": []} for k, n in self.graph["nodes"].items()}
        for edge in self.graph["edges"]:
            self.areas[edge["a"]]["neighbors"].append(edge["b"])
            self.areas[edge["b"]]["neighbors"].append(edge["a"])
        self.tags = {k: {"area": t["node"], "name": "Tag " + k, "location": self.label(t["node"])} for k, t in self.graph["tags"].items()}
        self.destinations = {k: {"area": k, "label": n["label"], "aliases": n["aliases"]} for k, n in self.graph["nodes"].items() if n["destination"]}
        return self.data

    def label(self, node):
        return self.areas.get(node, {}).get("label", node)

    def catalog(self):
        return [{"id": k, "label": n["label"], "aliases": n["aliases"], "type": "DESTINATION"} for k, n in self.destinations.items()]

    def select_destination(self, payload):
        kind, key = payload.get("type", "node"), str(payload.get("id", ""))
        tag = None
        if kind == "tag" and key in self.tags:
            tag, node = key, self.tags[key]["area"]
        else:
            node = key
        if node not in self.areas:
            raise ValueError("Choose a saved checkpoint or AprilTag.")
        return {"id": key, "type": kind, "area": node, "label": self.label(node), "tag_id": tag}

    def shortest_path(self, start, end):
        if start not in self.areas or end not in self.areas:
            return []
        queue, costs = [(0, start, [start])], {start: 0}
        while queue:
            cost, node, path = heapq.heappop(queue)
            if node == end:
                return path
            if cost > costs[node]:
                continue
            for edge in self.graph["edges"]:
                if node not in (edge["a"], edge["b"]):
                    continue
                nxt = edge["b"] if edge["a"] == node else edge["a"]
                value = cost + edge.get("distance", 1)
                if value < costs.get(nxt, float("inf")):
                    costs[nxt] = value
                    heapq.heappush(queue, (value, nxt, path + [nxt]))
        return []

    def graph_overlay(self, state):
        return None

    def observe(self, state, natural, april):
        now = time.monotonic()
        stale = now - state.location_at > 8
        if stale:
            state.previous_area = None
            state.heading = None
        tag_id = str(april.get("best_tag_id"))
        mapped = self.tags.get(tag_id)
        visible = april.get("status") == "VISIBLE" and bool(mapped)
        if visible:
            state.tag_count = state.tag_count + 1 if state.tag_candidate == tag_id else 1
            state.tag_candidate = tag_id
        else:
            state.tag_count, state.tag_candidate = 0, None
        state.tag_confirmed = visible and state.tag_count >= 2
        view = self.graph["views"].get(natural.get("stable_landmark")) if natural.get("confirmed_this_frame") else None
        active_route = self.shortest_path(state.current_area, state.destination["area"]) if state.destination else []
        target = None
        if not view or state.tag_confirmed:
            state.recovery_candidate, state.recovery_count = None, 0
        if state.tag_confirmed:
            target, source = mapped["area"], "APRILTAG"
            state.tag_lock_until = now + 2
        elif view:
            target, source = view["node"], "LANDMARK"
            if target != state.current_area and now < state.tag_lock_until:
                return
            if state.current_area and target != state.current_area and target not in self.areas.get(state.current_area, {}).get("neighbors", []):
                # A missed checkpoint must not lock out all subsequent landmarks.
                # Require stronger repeated visual evidence and a connected map.
                strong = natural.get("inliers", 0) >= 20 and natural.get("inlier_ratio", 0) >= 0.5
                connected = bool(self.shortest_path(state.current_area, target))
                candidate = natural.get("stable_landmark")
                if strong and connected:
                    state.recovery_count = state.recovery_count + 1 if state.recovery_candidate == candidate else 1
                    state.recovery_candidate = candidate
                else:
                    state.recovery_candidate, state.recovery_count = None, 0
                required = 2 if target in active_route[2:] else 3
                if state.recovery_count < required:
                    state.location_warning = "Confirming a different checkpoint. Hold the camera on its saved landmark."
                    return
                # Recovered location does not imply travel direction through skipped nodes.
                stale = True
        if target is None:
            return
        state.recovery_candidate, state.recovery_count = None, 0
        old = state.current_area
        if old != target:
            state.skipped_checkpoints = active_route[1:active_route.index(target)] if target in active_route[2:] else []
            incoming = bearing(self.graph, old, target) if old and not stale else None
            state.previous_area = old if incoming is not None else None
            state.heading = incoming
            state.heading_source = "travel" if incoming is not None else "assumed forward"
            state.current_area = target
        if view and view["node"] == target:
            state.heading = view["heading"]
            state.heading_source = "directional landmark"
        state.area_source, state.location_at, state.location_warning = source, now, None

    def update(self, state):
        area, dest = state.current_area, state.destination
        base = {"active": bool(dest), "destination": dest, "current_area": area,
                "area_label": self.label(area), "route": [], "arrived": False,
                "heading_source": getattr(state, "heading_source", "assumed forward"),
                "skipped_checkpoints": state.skipped_checkpoints}
        def result(message, kind, route=None, **extras):
            return {**base, "instruction": message, "type": kind, "route": route or [], **extras}
        if not dest:
            return result("Choose a destination, then start navigation.", "IDLE")
        if state.arrived:
            return result(f"Destination reached: {dest['label']}.", "ARRIVED", [area], arrived=True)
        scan = "a saved landmark or mapped AprilTag" if self.tags else "a saved landmark"
        if not area:
            return result(f"Scan {scan} to locate yourself.", "SCANNING")
        route = self.shortest_path(area, dest["area"])
        next_node = route[1] if len(route) > 1 else None
        if time.monotonic() - state.location_at > 8:
            expected = f" Next planned checkpoint: {self.label(next_node)}." if next_node else ""
            return result(f"Location is last known.{expected} Pause and scan {scan}.",
                          "RELOCALIZE", route, next_node=next_node)
        if state.location_warning:
            return result(state.location_warning, "VERIFY_LOCATION", route, next_node=next_node)
        if area == dest["area"]:
            # Last-known location and HOLD frames cannot produce a new arrival.
            fresh = time.monotonic() - state.location_at <= 1.2
            exact = dest["tag_id"] is None or (state.tag_confirmed and state.april.get("status") == "VISIBLE" and str(state.april.get("best_tag_id")) == dest["tag_id"] and time.monotonic() - state.april_at <= 1.2)
            if fresh and exact:
                state.arrived = True
                return result(f"Destination reached: {dest['label']}.", "ARRIVED", [area], arrived=True)
            return result("Scan the destination landmark or AprilTag to confirm arrival.", "CONFIRM_ARRIVAL", [area])
        if not route:
            return result("No connected route. Add the missing connection in Saved data.", "NO_ROUTE")
        target = bearing(self.graph, area, route[1])
        current = getattr(state, "heading", None)
        # Explicit testing assumption: face the first outgoing path if no view gives orientation.
        if current is None:
            current = target
            state.heading = target
            state.heading_source = "assumed forward"
        turn, phrase = turn_between(current, target)
        nxt = self.label(route[1])
        text = f"{phrase}, then continue toward {nxt}." if turn != "forward" else f"Continue forward toward {nxt}."
        return result(text, "GUIDANCE", route, turn=turn, next_node=route[1], heading_source=state.heading_source)

    def preview(self, start, destination, initial=None):
        path = self.shortest_path(start, destination)
        steps = []
        for a, b in zip(path, path[1:]):
            out = bearing(self.graph, a, b)
            current = out if initial is None else initial
            turn, phrase = turn_between(current, out)
            steps.append({"at": a, "next": b, "turn": turn,
                          "instruction": f"At {self.label(a)}: {phrase} toward {self.label(b)}."})
            initial = out
        return {"route": path, "steps": steps, "reachable": bool(path)}
