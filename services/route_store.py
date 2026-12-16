"""Single-floor datasets, anchors and recording state in one transactional SQLite file."""
import copy
import io
import json
import math
import re
import sqlite3
import uuid
import zipfile
from pathlib import Path

import cv2
import numpy as np


class Conflict(ValueError):
    pass


def identifier(prefix):
    return prefix + uuid.uuid4().hex[:12]


def empty_graph():
    return {"schema": 1, "floor": "single", "nodes": {}, "edges": [], "tags": {},
            "views": {}, "recording": None, "recordings": []}


def text(value, default=""):
    if value is None:
        return default
    if not isinstance(value, str) or len(value) > 160:
        raise ValueError("Names and instructions must be text, at most 160 characters.")
    return value.strip() or default


def heading(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Direction must be a finite angle.")
    return float(value) % 360


def tags_from(value):
    values = re.split(r"[,\s]+", value.strip()) if isinstance(value, str) else value
    if not isinstance(values, list):
        raise ValueError("Use comma-separated AprilTag IDs.")
    out = []
    for raw in values:
        if raw == "":
            continue
        if not re.fullmatch(r"\d{1,3}", str(raw)) or not 0 <= int(raw) <= 586:
            raise ValueError("tag36h11 IDs must be between 0 and 586.")
        key = str(int(raw))
        if key not in out:
            out.append(key)
    return out


def bearing(graph, a, b):
    for edge in graph["edges"]:
        if (edge["a"], edge["b"]) == (a, b):
            return edge["bearing"]
        if (edge["a"], edge["b"]) == (b, a):
            return (edge["bearing"] + 180) % 360
    return None


def validate(graph):
    if not isinstance(graph, dict) or graph.get("schema") != 1 or graph.get("floor") != "single":
        raise ValueError("This app accepts single-floor route data (schema 1) only.")
    for name in ("nodes", "tags", "views"):
        if not isinstance(graph.get(name), dict):
            raise ValueError(f"Invalid {name}.")
    if len(graph["nodes"]) > 1000 or len(graph["views"]) > 3000:
        raise ValueError("This test layout is too large.")
    for key, node in graph["nodes"].items():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) or not isinstance(node, dict):
            raise ValueError("Invalid checkpoint ID.")
        if not text(node.get("label")):
            raise ValueError("Each checkpoint needs a name.")
        if node.get("kind") not in {"area", "junction", "tag", "destination"}:
            raise ValueError("Unknown checkpoint type.")
        if not isinstance(node.get("destination"), bool) or not isinstance(node.get("aliases"), list):
            raise ValueError("Invalid destination fields.")
        for alias in node["aliases"]:
            text(alias)
    seen = set()
    if not isinstance(graph.get("edges"), list):
        raise ValueError("Invalid connections.")
    for edge in graph["edges"]:
        a, b = edge.get("a"), edge.get("b")
        if a not in graph["nodes"] or b not in graph["nodes"] or a == b:
            raise ValueError("A connection needs two different saved checkpoints.")
        pair = tuple(sorted((a, b)))
        if pair in seen:
            raise ValueError("Duplicate connection.")
        seen.add(pair)
        edge["bearing"] = heading(edge.get("bearing"))
        distance = edge.get("distance", 1)
        if isinstance(distance, bool) or not isinstance(distance, (int, float)) or not math.isfinite(distance) or distance <= 0:
            raise ValueError("Connection length must be positive.")
    for key, tag in graph["tags"].items():
        if tags_from([key]) != [key] or tag.get("node") not in graph["nodes"]:
            raise ValueError("Invalid tag assignment.")
    for key, view in graph["views"].items():
        if not re.fullmatch(r"v[a-f0-9]{12}", key) or view.get("node") not in graph["nodes"]:
            raise ValueError("Invalid landmark view.")
        view["heading"] = heading(view.get("heading"))
        text(view.get("label"))
    rec = graph.get("recording")
    if rec is not None:
        if not isinstance(rec, dict) or not isinstance(rec.get("steps"), list):
            raise ValueError("Invalid recording.")
        rec["heading"] = heading(rec.get("heading"))
        for step in rec["steps"]:
            if step.get("node") not in graph["nodes"]:
                raise ValueError("A recorded checkpoint is missing.")
    if not isinstance(graph.get("recordings"), list):
        raise ValueError("Invalid recording history.")


class RouteStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS layouts(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0, graph TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS photos(layout_id TEXT NOT NULL REFERENCES layouts(id) ON DELETE CASCADE,
                    view_id TEXT NOT NULL, image BLOB NOT NULL, PRIMARY KEY(layout_id, view_id));
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            if not db.execute("SELECT 1 FROM layouts").fetchone():
                key = identifier("l")
                db.execute("INSERT INTO layouts VALUES(?,?,0,?)", (key, "My first route", json.dumps(empty_graph())))
                db.execute("INSERT INTO settings VALUES('active',?)", (key,))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def snapshot(self, db=None):
        if db is None:
            with self.connect() as connection:
                return self.snapshot(connection)
        active = db.execute("SELECT value FROM settings WHERE key='active'").fetchone()[0]
        row = db.execute("SELECT * FROM layouts WHERE id=?", (active,)).fetchone()
        return {"layout_id": active, "name": row["name"], "revision": row["revision"],
                "graph": json.loads(row["graph"]),
                "layouts": [dict(r) for r in db.execute("SELECT id,name FROM layouts ORDER BY rowid")]}

    def photos(self):
        with self.connect() as db:
            snap = self.snapshot(db)
            return [(r["view_id"], bytes(r["image"])) for r in db.execute(
                "SELECT view_id,image FROM photos WHERE layout_id=?", (snap["layout_id"],))
                if r["view_id"] in snap["graph"]["views"]]

    @staticmethod
    def photo_bytes(raw):
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("Photo is too large (maximum 8 MB).")
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Photo could not be decoded.")
        if image.shape[1] > 640:
            image = cv2.resize(image, (640, max(1, round(image.shape[0] * 640 / image.shape[1]))))
        keypoints = cv2.ORB_create(nfeatures=800).detect(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), None)
        if len(keypoints) < 20:
            raise ValueError("Too few visual features. Face a distinctive sign, poster or textured landmark; or uncheck Save photo and use an AprilTag.")
        return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()

    def mutate(self, payload, raw_photo=None):
        photo = self.photo_bytes(raw_photo) if raw_photo else None
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            snap = self.snapshot(db)
            if payload.get("layout_id") != snap["layout_id"] or payload.get("revision") != snap["revision"]:
                raise Conflict("Data changed in another tab. Reload the saved data and try again.")
            graph, lid = snap["graph"], snap["layout_id"]
            action = payload.get("action")
            if action == "new_layout":
                key = identifier("l")
                db.execute("INSERT INTO layouts VALUES(?,?,0,?)", (key, text(payload.get("name"), "Untitled route"), json.dumps(empty_graph())))
                db.execute("UPDATE settings SET value=? WHERE key='active'", (key,))
                return self.snapshot(db)
            if action == "select_layout":
                key = payload.get("id")
                if not db.execute("SELECT 1 FROM layouts WHERE id=?", (key,)).fetchone():
                    raise ValueError("Layout not found.")
                db.execute("UPDATE settings SET value=? WHERE key='active'", (key,))
                return self.snapshot(db)
            if action == "rename_layout":
                db.execute("UPDATE layouts SET name=? WHERE id=?", (text(payload.get("name"), snap["name"]), lid))
            elif action == "start_recording":
                if graph["recording"]:
                    raise ValueError("Finish the current recording first.")
                graph["recording"] = {"id": identifier("r"), "name": text(payload.get("name"), "Walked path"),
                                      "heading": heading(payload.get("heading", 0)), "steps": []}
            elif action == "finish_recording":
                if not graph["recording"]:
                    raise ValueError("No active recording.")
                graph["recordings"].append(graph["recording"])
                graph["recording"] = None
            elif action in {"add_node", "record_step"}:
                rec = graph["recording"] if action == "record_step" else None
                if action == "record_step" and rec is None:
                    raise ValueError("Start recording first.")
                existing = payload.get("existing")
                if existing and existing not in graph["nodes"]:
                    raise ValueError("Checkpoint no longer exists.")
                node_id = existing or identifier("n")
                previous = rec["steps"][-1]["node"] if rec and rec["steps"] else None
                if previous == node_id:
                    raise ValueError("You are already at this checkpoint. Use Saved data to add another view.")
                direction = heading(payload.get("heading", 0))
                if rec:
                    turn = payload.get("turn", "forward")
                    if turn not in {"forward", "left", "right", "back"}:
                        raise ValueError("Choose the turn taken at the previous checkpoint.")
                    direction = (rec["heading"] + {"forward": 0, "right": 90, "left": -90, "back": 180}[turn]) % 360 if previous else rec["heading"]
                if not existing:
                    graph["nodes"][node_id] = {"label": text(payload.get("label"), f"P{len(graph['nodes']) + 1}"),
                        "kind": payload.get("kind", "area"), "destination": bool(payload.get("destination", True)),
                        "aliases": [text(s) for s in payload.get("aliases", "").split(",") if s.strip()]}
                edge_added = False
                if previous:
                    old = bearing(graph, previous, node_id)
                    if old is not None and abs((old - direction + 180) % 360 - 180) > 1:
                        raise ValueError("This saved connection has a different direction. Check the turn or edit the connection first.")
                    if old is None:
                        graph["edges"].append({"a": previous, "b": node_id, "bearing": direction, "distance": 1})
                        edge_added = True
                added_tags = self.assign_tags(graph, node_id, payload.get("tags", ""))
                view = self.add_photo(db, lid, graph, node_id, direction, payload, photo) if photo else None
                if rec:
                    rec["steps"].append({"node": node_id, "heading": direction, "created": not bool(existing),
                                         "edge_added": edge_added, "tags_added": added_tags, "view_added": view})
                    rec["heading"] = direction
            elif action == "undo_step":
                rec = graph["recording"]
                if not rec or not rec["steps"]:
                    raise ValueError("No recorded step to undo.")
                step = rec["steps"].pop()
                node = step["node"]
                if step["created"]:
                    self.remove_node(graph, node)
                else:
                    for tag in step.get("tags_added", []):
                        graph["tags"].pop(tag, None)
                    graph["views"].pop(step.get("view_added"), None)
                    if step["edge_added"] and rec["steps"]:
                        prev = rec["steps"][-1]["node"]
                        graph["edges"] = [e for e in graph["edges"] if {e["a"], e["b"]} != {prev, node}]
                rec["heading"] = rec["steps"][-1]["heading"] if rec["steps"] else step["heading"]
            elif action == "edit_node":
                node = self.node(graph, payload)
                if "label" in payload:
                    node["label"] = text(payload["label"], node["label"])
                node["kind"] = payload.get("kind", node["kind"])
                node["destination"] = bool(payload.get("destination", node["destination"]))
                if "aliases" in payload:
                    node["aliases"] = [text(s) for s in payload["aliases"].split(",") if s.strip()]
                if "tags" in payload:
                    wanted = tags_from(payload["tags"])
                    self.assign_tags(graph, payload["id"], wanted)
                    graph["tags"] = {k: v for k, v in graph["tags"].items() if v["node"] != payload["id"] or k in wanted}
            elif action == "delete_node":
                self.node(graph, payload)
                if graph["recording"]:
                    raise ValueError("Finish recording before deleting checkpoints.")
                self.remove_node(graph, payload["id"])
            elif action == "add_view":
                self.node(graph, payload)
                if photo is None:
                    raise ValueError("Capture or upload a landmark photo first.")
                self.add_photo(db, lid, graph, payload["id"], heading(payload.get("heading", 0)), payload, photo)
            elif action == "edit_view":
                view = graph["views"].get(payload.get("id"))
                if not view:
                    raise ValueError("View not found.")
                view["heading"] = heading(payload.get("heading"))
                view["label"] = text(payload.get("label"), view["label"])
            elif action == "delete_view":
                graph["views"].pop(payload.get("id"), None)
            elif action == "connect":
                a, b = payload.get("a"), payload.get("b")
                direction = heading(payload.get("heading", 0))
                distance = float(payload.get("distance") or 1)
                graph["edges"] = [e for e in graph["edges"] if {e["a"], e["b"]} != {a, b}]
                graph["edges"].append({"a": a, "b": b, "bearing": direction, "distance": distance})
            elif action == "disconnect":
                if graph["recording"]:
                    raise ValueError("Finish recording before deleting connections.")
                graph["edges"] = [e for e in graph["edges"] if {e["a"], e["b"]} != {payload.get("a"), payload.get("b")}]
            elif action != "rename_layout":
                raise ValueError("Unknown edit action.")
            validate(graph)
            for row in db.execute("SELECT view_id FROM photos WHERE layout_id=?", (lid,)).fetchall():
                if row[0] not in graph["views"]:
                    db.execute("DELETE FROM photos WHERE layout_id=? AND view_id=?", (lid, row[0]))
            db.execute("UPDATE layouts SET graph=?, revision=revision+1 WHERE id=?", (json.dumps(graph), lid))
            return self.snapshot(db)

    @staticmethod
    def node(graph, payload):
        node = graph["nodes"].get(payload.get("id"))
        if not node:
            raise ValueError("Checkpoint not found.")
        return node

    @staticmethod
    def assign_tags(graph, node, ids):
        added = []
        for tag in tags_from(ids):
            old = graph["tags"].get(tag)
            if old and old["node"] != node:
                raise ValueError(f"AprilTag {tag} already belongs to {graph['nodes'][old['node']]['label']}. Edit that checkpoint to reassign it.")
            if not old:
                added.append(tag)
            graph["tags"][tag] = {"node": node}
        return added

    @staticmethod
    def remove_node(graph, node):
        graph["nodes"].pop(node, None)
        graph["edges"] = [e for e in graph["edges"] if node not in (e["a"], e["b"])]
        for field in ("tags", "views"):
            graph[field] = {k: v for k, v in graph[field].items() if v["node"] != node}
        graph["recordings"] = [r for r in graph["recordings"] if all(s["node"] != node for s in r["steps"])]

    @staticmethod
    def add_photo(db, lid, graph, node, direction, payload, photo):
        key = identifier("v")
        graph["views"][key] = {"node": node, "heading": direction,
                                "label": text(payload.get("view_label"), "Recorded view")}
        db.execute("INSERT INTO photos VALUES(?,?,?)", (lid, key, photo))
        return key

    def export(self):
        output = io.BytesIO()
        with self.connect() as db:
            db.execute("BEGIN")
            snap = self.snapshot(db)
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("route.json", json.dumps({"name": snap["name"], "graph": snap["graph"]}, indent=2))
                for row in db.execute("SELECT view_id,image FROM photos WHERE layout_id=?", (snap["layout_id"],)):
                    archive.writestr(f"photos/{row['view_id']}.jpg", row["image"])
        return output.getvalue()

    def import_copy(self, raw):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if sum(f.file_size for f in archive.infolist()) > 40 * 1024 * 1024:
                    raise ValueError("Backup expands beyond 40 MB.")
                data = json.loads(archive.read("route.json"))
                graph = data["graph"]
                validate(graph)
                photos = [(key, self.photo_bytes(archive.read(f"photos/{key}.jpg"))) for key in graph["views"]]
        except (zipfile.BadZipFile, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Choose a route backup exported by this app.") from exc
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            key = identifier("l")
            db.execute("INSERT INTO layouts VALUES(?,?,0,?)", (key, text(data.get("name"), "Imported route") + " (copy)", json.dumps(graph)))
            db.executemany("INSERT INTO photos VALUES(?,?,?)", [(key, vid, photo) for vid, photo in photos])
            db.execute("UPDATE settings SET value=? WHERE key='active'", (key,))
            return self.snapshot(db)
