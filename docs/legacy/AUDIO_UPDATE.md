# Shared audio update

This package applies the agreed audio step to BTP_Landmark_AprilTag_Navigation.zip.
The existing interface, Python services, model weights and route data are retained.

## Run

Extract the ZIP into a new folder. Use the Python environment in which the
original app runs. If necessary, install `requirements.txt`, then run:

```text
python app.py
```

Open http://127.0.0.1:5000 and press Ctrl+F5 to reload the JavaScript.

## Changed behavior

- All app, destination, navigation and detection speech shares one scheduler.
- Urgent warnings (the existing backend's priority 3) interrupt ordinary speech
  and hold navigation until that urgent state clears.
- Ordinary warnings wait for the current utterance. A waiting navigation
  instruction gets a turn after an ordinary warning.
- The latest message per source replaces an older queued message.
- Changed detection scenes invalidate old warnings. Fresh frames refresh valid
  waiting warnings; stale frames cannot keep them alive.
- Navigation is acknowledged only after successful speech completion. Cancelled
  instructions remain eligible while still relevant; completed turns do not
  repeat on every frame.
- Route changes, Clear, Stop and camera changes cancel obsolete route speech.
- Destination prompts use the same scheduler and repeat eight seconds after
  successful completion while waiting for microphone input.

In the browser console (F12), `feedbackAudio.getState()` returns the currently
speaking message, queued messages, and a route hold reason when applicable.

## Software checks

```text
node tests/test_shared_audio.js
node tests/test_natural_frontend.js
node tests/test_frontend.js
node tests/test_voice_frontend.js
python -m unittest discover -s tests -p "test_*.py"
```

Node is only needed to run the JavaScript tests. The app itself still runs with
Flask and a browser. Audio tests use controlled browser mocks; an actual webcam
and audible speech rehearsal is still required.

## Scope

This update changes speech scheduling, not obstacle classification or route
clearance estimation. The existing priority labels determine which warnings
are urgent. Allowing route speech is not a measurement that a path is clear.
If detection is stale, route speech is held until a fresh result arrives.

The example graph still has empty turn instructions and the landmark folders
have no reference photos. This audio update does not yet add the directional
landmark workflow, test controls, guided route recorder or database.

Production files changed: `static/js/audio.js`, `static/js/app.js`, and
`static/js/natural_landmarks.js`. Tests were added or updated for the new API.
