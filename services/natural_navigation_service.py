"""Configurable landmark connections, floor transitions and AprilTag correction."""
from collections import deque
import json
import time

from natural_landmark_config import NaturalConfig as C


class NaturalNavigationService:
    def __init__(self, map_path=None):
        self.map_path = map_path or C.MAP_PATH
        self.reload()

    def reload(self):
        data = json.loads(self.map_path.read_text(encoding="utf-8"))
        areas, tags, destinations = (data.get(k, {}) for k in ("areas", "tags", "destinations"))
        if not all(isinstance(x, dict) for x in (areas, tags, destinations)):
            raise ValueError("areas, tags and destinations must be JSON objects.")
        for key, area in areas.items():
            if not isinstance(area, dict) or not isinstance(area.get("neighbors", []), list):
                raise ValueError(f"Invalid area definition: {key}")
            for neighbor in area.get("neighbors", []):
                if neighbor not in areas:
                    raise ValueError(f"Unknown neighbor {neighbor} of {key}.")
            transitions = area.get("transitions", {})
            if not isinstance(transitions, dict):
                raise ValueError(f"Invalid transitions for {key}.")
            for target, edge in transitions.items():
                if target not in area.get("neighbors", []) or not isinstance(edge, dict):
                    raise ValueError(f"Invalid transition {key} -> {target}.")
                if edge.get("kind", "walk") not in {"walk", "stairs", "lift"}:
                    raise ValueError(f"Invalid connector at {key} -> {target}.")
                if not isinstance(edge.get("by_approach", {}), dict):
                    raise ValueError(f"Invalid approach instructions for {key}.")
                for approach, instruction in edge.get("by_approach", {}).items():
                    if approach not in areas or not isinstance(instruction, str):
                        raise ValueError(f"Invalid approach instruction for {key}.")
                if "instruction" in edge and not isinstance(edge["instruction"], str):
                    raise ValueError(f"Invalid instruction at {key}.")
        for tag_id, tag in tags.items():
            if not isinstance(tag, dict) or (tag.get("area") is not None and tag["area"] not in areas):
                raise ValueError(f"Invalid area for tag {tag_id}.")
        for dest_id, dest in destinations.items():
            if not isinstance(dest, dict) or dest.get("area") not in areas:
                raise ValueError(f"Invalid area for destination {dest_id}.")
            tag_id = dest.get("tag_id")
            if tag_id is not None:
                tag = tags.get(str(tag_id))
                if tag is None or tag.get("area") != dest["area"]:
                    raise ValueError(f"Destination {dest_id} and tag {tag_id} must have the same configured area.")
        self.data, self.areas, self.tags, self.destinations = data, areas, tags, destinations
        return data

    def label(self, area):
        return self.areas.get(area, {}).get("label", area)

    def shortest_path(self, start, goal):
        if start not in self.areas or goal not in self.areas:
            return []
        queue, visited = deque([[start]]), {start}
        while queue:
            path = queue.popleft()
            if path[-1] == goal:
                return path
            for nxt in self.areas[path[-1]].get("neighbors", []):
                if self.can_cross(path[-1], nxt) and nxt not in visited:
                    visited.add(nxt)
                    queue.append(path + [nxt])
        return []

    def select_destination(self, payload):
        dtype, did = payload.get("type", "node"), str(payload.get("id", ""))
        if dtype == "area" and did in self.areas:
            return {"type": "area", "id": did, "area": did, "label": self.label(did), "tag_id": None}
        if dtype == "tag" and did in self.tags:
            tag = self.tags[did]
            if tag.get("area") not in self.areas:
                raise ValueError(f"Assign AprilTag {did} to its real area in config/natural_building_map.json.")
            return {"type": "tag", "id": did, "area": tag["area"],
                    "label": tag.get("location", f"Tag {did}"), "tag_id": did}
        if dtype == "node":
            meta = self.destinations.get(did)
            if not meta:
                raise ValueError(f"Map destination {did} in config/natural_building_map.json.")
            return {"type": "node", "id": did, "label": meta.get("label", did),
                    "area": meta["area"],
                    "tag_id": str(meta["tag_id"]) if meta.get("tag_id") is not None else None}
        raise ValueError("Unknown natural-navigation destination.")

    def update(self, state):
        area, dest = state.current_area, state.destination
        base = {"active": bool(dest), "destination": dest, "route": [], "arrived": False,
                "current_area": area, "area_label": self.label(area), "type": "IDLE"}
        def result(text, kind, route=None, arrived=False):
            return {**base, "instruction": text, "type": kind,
                    "route": route or [], "arrived": arrived}
        if not dest:
            return result("Choose a destination to start area navigation.", "IDLE")
        if state.arrived:
            return result(f"Destination reached: {dest['label']}.", "ARRIVED", [area] if area else [], True)
        april = state.april
        # HOLD and expired results may never confirm arrival.
        visible = state.tag_confirmed and april.get("status") == "VISIBLE" and time.monotonic() - state.april_at <= C.HOLD_SECONDS
        if dest["tag_id"] is not None and visible and str(april.get("best_tag_id")) == dest["tag_id"]:
            state.arrived = True
            return result(f"Destination reached: {dest['label']}.", "ARRIVED", [area] if area else [], True)
        if not area:
            return result("Scan a natural landmark to identify the current area.", "SCANNING")
        if state.location_warning:
            return result(state.location_warning, "VERIFY_LOCATION")
        if time.monotonic() - state.location_at > 8.0:
            return result("Location is last known. Scan a landmark or AprilTag before continuing.", "RELOCALIZE")
        if area == dest["area"]:
            if dest["type"] == "area":
                state.arrived = True
                return result(f"Area reached: {dest['label']}.", "ARRIVED", [area], True)
            if dest["tag_id"] is None:
                return result(f"You are in {self.label(area)}. No AprilTag is configured to confirm {dest['label']}.", "TAG_NOT_CONFIGURED", [area])
            return result(f"You are in {self.label(area)}. Look for the AprilTag for {dest['label']}.", "FIND_TAG", [area])
        route = self.shortest_path(area, dest["area"])
        if not route:
            return result(f"No configured area route from {self.label(area)} to {self.label(dest['area'])}.", "NO_ROUTE")
        nxt = route[1]
        edge = self.edge(area, nxt)
        floor = self.areas[nxt].get("floor")
        if self.areas[area].get("floor") != floor:
            text = f"Use the {edge['kind']} toward floor {floor}. Confirm the new floor with a landmark or AprilTag."
            return result(text, "FLOOR_TRANSITION", route)
        instructions = edge.get("by_approach", {})
        text = instructions.get(state.previous_area) or edge.get("instruction")
        if not text:
            text = f"Next landmark: {self.label(nxt)}. Scan the next landmark or a junction tag; direction is not configured."

        return result(text, "NEXT_AREA", route)

    def graph_overlay(self, state):
        return None

    def catalog(self):
        return [{"id": key, "label": value.get("label", key),
                 "aliases": value.get("aliases", []), "type": "DESTINATION"}
                for key, value in self.destinations.items()]

    def edge(self, start, end):
        return self.areas.get(start, {}).get("transitions", {}).get(end, {})

    def can_cross(self, start, end):
        a, b = self.areas[start].get("floor"), self.areas[end].get("floor")
        return a == b or (a is not None and b is not None and
                         self.edge(start, end).get("kind") in {"stairs", "lift"})

    def observe(self, state, natural, april):
        now = time.monotonic()
        approach_fresh = now - state.location_at <= 8.0
        if not approach_fresh:
            state.previous_area = None
        tag_id = str(april.get("best_tag_id"))
        tag = self.tags.get(tag_id, {})
        visible = april.get("status") == "VISIBLE" and tag.get("area") in self.areas
        if visible:
            state.tag_count = state.tag_count + 1 if state.tag_candidate == tag_id else 1
            state.tag_candidate = tag_id
        else:
            state.tag_count, state.tag_candidate = 0, None
        state.tag_confirmed = visible and state.tag_count >= 2
        if state.tag_confirmed:
            target = tag["area"]
            source = "APRILTAG_CORRECTION"
            state.tag_lock_until = now + 3.0
            state.location_warning = None
        else:
            target = natural.get("stable_landmark") if natural.get("confirmed_this_frame") else None
            source = "NATURAL_LANDMARK"
            if target not in self.areas:
                return
            if target != state.current_area and now < state.tag_lock_until:
                return
            if state.current_area and target != state.current_area:
                if target not in self.areas[state.current_area].get("neighbors", []) or not self.can_cross(state.current_area, target):
                    state.location_warning = "Unexpected landmark location. Scan a mapped AprilTag to correct your position."
                    return
            state.location_warning = None
        if target != state.current_area:
            old = state.current_area
            # A correcting tag may jump areas; that does not establish approach direction.
            state.previous_area = old if approach_fresh and old and target in self.areas[old].get("neighbors", []) and self.can_cross(old, target) else None
            state.current_area = target
        state.area_source = source
        state.location_at = now
