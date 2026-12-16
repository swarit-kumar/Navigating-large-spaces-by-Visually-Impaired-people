# Start here: landmark navigation and AprilTag correction

1. Extract this ZIP. Work in `BTP_Wall_Voice_Integrated` (there is no duplicate app).
2. Use the Python environment where the teammate app runs. If needed: `python -m pip install -r requirements.txt`.
3. Add photos to `landmarks/P1/`, `landmarks/P2/`, `landmarks/P3/`. Use several clear, textured views from both approach directions and around each turn. Different floors must have distinct area IDs and distinct reference scenes. Photos are not bundled.
4. Review `config/natural_building_map.json`. It contains the mappings you supplied: Hall Start/tag 0/P1; A301/tag 1/P1; A302/tag 2/P2; A303/tag 3/P2; Discussion Room/tag 4/P3; A304/tag 5/P3. P1–P2–P3 connections are retained. Floors remain null because their physical values were not supplied.
5. Double-click `run_app.bat` or run `python app.py`. Open http://127.0.0.1:5000 in Chrome/Edge. Allow camera and microphone. Start → scan landmark or mapped AprilTag → speak destination → navigate. You can say “A three hundred one”, “Hall Start”, or “Discussion Room”.
6. Reload photos/connections after configuration changes. This resets localization and the current route; select the destination again.

## What was removed and preserved
The fixed floor image, coordinate map, map-click location, hard-coded floor router, Wi-Fi localization/models, and duplicate app folder are removed. The map space is now a picture placeholder in the same card. No metric distances or unverified compass turns are produced. The image can later replace the paragraph `navigationPicturePlaceholder` in `templates/index.html`; it has no routing role.

Object/wall detection, their models, thresholds, camera scheduling, and speech priority modules are unchanged. Voice normalization and alternative-transcript handling are retained; the destination catalog now comes from your configuration. New destinations need no floor-graph code changes: add a unique ID, label, aliases, area and optional tag_id to `destinations`.

## Connections are still necessary
Removing a floor-plan image does not tell the app which places connect. The JSON describes landmark connections, not coordinates. A site must supply its own photos, tag assignments and connections. Without a verified direction, the app names the next landmark and asks for another observation; it does not guess left/right.

Example only: for a turn at P2 when arriving from P1, add this to P2 (only if physically correct):

```json
"transitions": {
  "P3": {
    "kind": "walk",
    "by_approach": {"P1": "Turn left toward Area P3."}
  }
}
```

A turn instruction in `by_approach` is spoken only after that approach has been observed. Configure the reverse direction separately. Use `instruction` only for a direction-independent description, e.g. “Follow the signs toward the lift”; never place an unconditional left/right command there. A tag correction across nonadjacent areas clears the assumed approach.

## Different floors
Assign each area's `floor` a consistent string, e.g. `"3"` or `"4"`. Create separate landing areas and photos for each floor. Connect the actual landings in `neighbors`, and give each cross-floor transition `"kind": "stairs"` or `"kind": "lift"`. Configure the reverse transition too. A cross-floor edge without a connector is excluded from routing. A transition between a known floor and an unspecified floor is also excluded.

See `config/floor_connection_example.json` for a standalone example. It is documentation, not loaded by the app. Do not merge it without verifying the physical layout. Reaching a new floor requires a new stable landmark observation or confirmed mapped tag; time alone never changes floors. This does not detect steps, assess stair safety, or track continuous position.

## Localization rules
- ORB matches multiple reference views; up to five candidates receive RANSAC verification. Similar-strength matches to different areas are rejected.
- Two consecutive landmark detections establish a stable area. Neighbor checks reject implausible jumps.
- Two consecutive visible, quality-filtered AprilTag observations can initialize or correct the area, including floor corrections; HOLD results cannot.
- Tags take priority briefly after correction to avoid immediate landmark reversal.
- A room destination needs its exact configured tag for arrival. An area destination needs fresh localization.
- After eight seconds without an accepted location, guidance asks for another landmark/tag observation. Last-known location is retained but is not presented as continuous tracking.

## Before a corridor demo
Test both directions through each turn; test missed/ambiguous photos, a wrong landmark corrected by a tag, stairs/lift landings, and the exact destination tag. Confirm wall/object warnings still take speech priority. Automated synthetic tests cannot establish real-world recognition accuracy or multi-floor performance. Camera, microphone, and corridor validation must be done on your machine.

Run checks: `python -m unittest discover -s tests -p "test_*.py"`, then `node tests/test_frontend.js`, `node tests/test_natural_frontend.js`, and `node tests/test_voice_frontend.js` (Node is needed for these development checks only).
