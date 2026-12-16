# Single-floor indoor navigation test app

This version includes the full **Record Path → Saved data → Navigate** workflow.
For the latest speech fixes, small-space testing and how to retain existing
data, read **UPDATE_NOTES.md** first.
Use your own physical layout. There is no predefined P1/P2/P3 ordering or U/zigzag
layout loaded into navigation. An empty database is created on the first run.

## Run

1. Extract this ZIP into a **new folder**. Do not run it from inside the ZIP.
2. Open a terminal in `BTP_Wall_Voice_Integrated` and activate your existing Python
   environment. If needed, run `python -m pip install -r requirements.txt`.
3. Run `python app.py`, or double-click `run_app.bat` on Windows.
4. Open **http://localhost:5000** in Chrome or Edge. Refresh with **Ctrl+F5** if
   an earlier app was open. Allow the webcam when you press **Start camera**.

The original YOLO and wall-model files are included. The camera, speech output,
typed/list destinations, and local data storage do not require a cloud database.
Browser speech recognition may require internet; the destination list works
without microphone recognition.

## First test: put data in the app

1. Give your layout a name with **Rename current**, or use **New layout**. You can
   keep straight, U and zigzag tests in separate layouts without overwriting them.
2. Press **Start camera**. Select the laptop's built-in webcam. Use
   **Obstacle + wall detection** to include detection, or uncheck it for an
   explicit localisation-only test. Navigation audio works in either mode.
3. In **Record Path**, press **Start recording**. The initial facing direction
   can stay at **Initial forward** for a new independent route.
4. At the first checkpoint, face along the path. Name it or accept the automatic
   name. Enter its AprilTag ID or click **Use visible tag**. Keep **Save webcam
   landmark photo** checked to capture the view. Press **Save this checkpoint**.
5. Walk to the next checkpoint. Save one **at every corner before turning**, at
   each destination, and at intermediate recognisable places along long segments.
   While saving, keep facing the direction you were travelling in.
6. Choose the **turn taken at the previous checkpoint**. If you walked straight
   from the previous checkpoint to this one, select Forward. If you turned left
   at the previous checkpoint and then walked here, select Left. Save.
7. Continue and press **Finish recording**. Each save is immediately committed
   to the database. If the page closes mid-recording, reopen the layout to resume.

The turn selector describes the segment you **just walked**, not the turn you
plan to take next. For example, save a corner while arriving; turn there; walk to
the next checkpoint; then record that turn when saving the next checkpoint.
For a U-shaped corridor, record each ordinary corner separately. “Turn around”
means a 180° reversal at a checkpoint, not a whole U-shaped corridor.

You can save tag-only checkpoints by unchecking the photo option. You can also
save landmark-only checkpoints with no tag ID. Draft checkpoints with neither
are allowed but flagged: add an anchor before expecting live localisation there.
Names, tag IDs, aliases and photos need no manual Python or JSON edits.

## What to add, and where

| Data | Place in the app |
| --- | --- |
| Area / checkpoint / corner | Record Path, or Saved data → Add or edit a checkpoint |
| AprilTag ID(s) | Checkpoint's AprilTag IDs field; one ID belongs to one checkpoint per layout |
| Natural landmark photo | Record Path capture, or Saved data → Directional landmark views |
| Opposite-direction landmark | Select that same checkpoint; face the other neighbour; add another view |
| Destination | Check “Allow as destination” / “Destination” on a checkpoint |
| Spoken destination names | Saved data → Voice aliases, separated by commas |
| Left/right/180° turn | Record Path → turn taken at the previous checkpoint |
| Extra connection / branch | Saved data → Connect checkpoints |
| Correct a wrong turn | Edit the connection's direction in Saved data, or Undo last checkpoint while recording |
| Backup including photos | Download route backup; Import backup restores it as a new layout |

## Natural landmark direction and reverse journeys

Each checkpoint can have several **directional views**. A view records the
checkpoint and the direction the camera faced when the photo was taken.
After recording, go to **Saved data**, select a checkpoint, face an adjacent
checkpoint, choose **Facing → Toward [neighbour]**, and add a webcam photo (or
upload a photo taken from that same position and direction). Repeat facing the
other way for the reverse journey. Choose distinctive signs, posters, door
features or objects; nearly identical corridor walls may be ambiguous.

Connections work in both directions. Turn instructions are computed from the
incoming and outgoing connections; left turns therefore become right turns on
the reversed path when appropriate. There is no dependency on ascending tag IDs.
All directions are relative to the layout's initial forward direction, **not
magnetic north**. To extend a saved graph, reuse an existing checkpoint and choose
an existing directed connection as the new recording's starting facing direction.

At navigation startup, a recognised directional view supplies orientation.
When only a tag gives location, the app uses the agreed assumption that you face
forward along the first chosen connection. A single distinct tag is sufficient;
two repeated clear frames confirm it. It does not wait for two different tags.
Tag observations correct location. Natural landmarks provide visual localisation
and directional context. A tag correction cannot inherit direction from an
unrelated distant checkpoint.

## Navigate and test

1. Finish the recording. Review **Saved data** warnings and connections.
2. Open **Navigate** and choose a checkpoint or an exact AprilTag destination.
   You may speak a saved destination/alias, then press **Start navigation**.
3. Face your intended initial walking direction. Let the camera recognise a
   saved view or mapped tag. Follow the displayed/spoken instruction.
4. At successive checkpoints the route advances or is recalculated from the
   corrected location. Arrival is announced only after fresh destination evidence.
5. Use **Repeat instruction**, **Stop navigation**, and **Stop camera** as needed.
   Stopping the camera also stops navigation and clears queued speech.
6. Use **Preview saved route without walking** to inspect forward and reverse
   instructions before the physical walk. Preview does not simulate live location.

The app cannot measure movement between anchors or automatically discover
corridor geometry from walking. You supply turns by one selection when recording.
If no location evidence arrives for 8 seconds, guidance asks for relocalisation.
Place checkpoints close enough for your test pace and camera view. Approximate
tag range depends on the existing tag-size and camera settings in `config.py`;
no new calibration assumptions were introduced.

## Audio coordination

The detection/audio merge is described in **START_HERE_MERGE.md**.

- Navigation, AprilTag/landmark, obstacle and wall speech share one FIFO queue.
- There is no audio priority, interruption, hazard-based speech hold or expiry of
  accepted messages. Each message starts after the previous one finishes.
- Distinct simultaneous obstacle and wall cues are both queued. Repeated identical
  polling submissions already playing/waiting are represented by one message.
- Explicit Stop navigation clears waiting navigation messages; Stop detection
  clears waiting detection messages. The current sentence always finishes.
- The former directional-avoidance extension and extra fallback warning are removed.

## Data and portability

All new layouts, graph connections, tags, landmark images, and in-progress walks
are stored in **`data/navigation.sqlite3`**. Keep that file when updating the app.
Export a route backup before moving data to another computer; the exported ZIP
contains `route.json` and its photos. Import does not replace existing layouts.
You can also copy the entire `data` folder while the app is stopped. Set the
`BTP_DATA_DIR` environment variable only if you want to keep data elsewhere.

The UI and production API support a single floor; there is no bottom map or
floor selector. Original file-based sample maps and historical modules remain
in the source for reference, but **the running app reads the SQLite database**.
Older instructions are under `docs/legacy` and are superseded by this README.

## Validation and test commands

From this folder:

```text
python -m unittest discover -s tests -p "test_*.py"
node tests/test_shared_audio.js
node tests/test_frontend.js
```

Tests cover original detection logic, shared speech, database persistence,
record/resume/undo, duplicate-tag rejection, import/export with photos, actual ORB
matching, actual AprilTag decoding, arrival/staleness, and forward/reverse routing
on straight, U and zigzag graphs. These automated checks do not substitute for
measuring accuracy and latency on your laptop in the real corridor.


### Phone demo and missed checkpoints

Start the backend as usual. On a phone, open the HTTPS address you use to reach
that backend and allow camera access. A plain HTTP laptop LAN address generally
cannot open the phone camera. The app prefers the rear camera; use the Camera
menu to switch lenses if needed. For the most reliable photo matching, hold
the phone in the same orientation and face the same way as during recording.

If navigation misses a checkpoint, point the camera at the next visible saved
landmark. A strong match confirmed across several frames can advance the route
and the display will list the skipped checkpoints. Until there is visual
confirmation, the app displays the last known location and the next planned
checkpoint. It does not infer a turn or arrival from time alone.

The included active “U turn” layout works with saved photos. To use AprilTags
as location anchors, assign each tag ID to the correct checkpoint in Saved
data. The older “Updated wali” layout has no connection between P8 and P9;
add it with the physically correct direction if you want to route across them.
