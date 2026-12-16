"""Data editor APIs share the localisation lock: readers see complete graph revisions."""
import io
import json

from flask import Blueprint, jsonify, request, send_file

from services.route_store import Conflict


def install_route_editor(app, store):
    bp = Blueprint("route_editor", __name__)
    ext = app.extensions["natural_landmarks"]
    lock, navigation, detector = ext["lock"], ext["navigation"], ext["detector"]

    def refresh():
        navigation.reload()
        detector.reload_references()
        ext["states"].clear()

    def report(snapshot):
        graph = snapshot["graph"]
        anchored = {t["node"] for t in graph["tags"].values()} | {v["node"] for v in graph["views"].values()}
        isolated = set(graph["nodes"]) - {n for e in graph["edges"] for n in (e["a"], e["b"])}
        warnings = [f"{graph['nodes'][n]['label']}: add a landmark photo or AprilTag before live testing." for n in graph["nodes"] if n not in anchored]
        if len(graph["nodes"]) > 1:
            warnings += [f"{graph['nodes'][n]['label']}: no connections yet." for n in isolated]
        return {"success": True, **snapshot, "warnings": warnings, "reference_count": len(detector.references)}

    @bp.get("/data")
    def get_data():
        with lock:
            return jsonify(report(store.snapshot()))

    @bp.post("/data/edit")
    def edit():
        with lock:
            try:
                body = json.loads(request.form["payload"]) if "payload" in request.form else request.get_json(silent=True)
                if not isinstance(body, dict):
                    raise ValueError("Edit must contain a JSON object.")
                upload = request.files.get("photo")
                snap = store.mutate(body, upload.read() if upload else None)
                refresh()
                return jsonify(report(snap))
            except Conflict as exc:
                return jsonify(success=False, error=str(exc)), 409
            except (ValueError, TypeError, KeyError) as exc:
                return jsonify(success=False, error=str(exc)), 400

    @bp.get("/data/photo/<view_id>")
    def photo(view_id):
        with lock:
            for key, raw in store.photos():
                if key == view_id:
                    return send_file(io.BytesIO(raw), mimetype="image/jpeg", max_age=0)
        return jsonify(error="Photo not found."), 404

    @bp.get("/data/export")
    def export():
        with lock:
            raw = store.export()
        return send_file(io.BytesIO(raw), mimetype="application/zip", as_attachment=True, download_name="route_backup.zip")

    @bp.post("/data/import")
    def import_backup():
        with lock:
            try:
                if "backup" not in request.files:
                    raise ValueError("Choose a route backup ZIP.")
                snap = store.import_copy(request.files["backup"].read())
                refresh()
                return jsonify(report(snap))
            except (ValueError, TypeError, KeyError) as exc:
                return jsonify(success=False, error=str(exc)), 400

    @bp.get("/data/preview")
    def preview():
        with lock:
            try:
                initial = request.args.get("heading")
                result = navigation.preview(request.args.get("start"), request.args.get("destination"), float(initial) if initial else None)
                return jsonify(success=True, **result)
            except ValueError as exc:
                return jsonify(success=False, error=str(exc)), 400

    app.register_blueprint(bp)
    app.extensions["route_store"] = store
