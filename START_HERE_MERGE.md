# V2 detection + teammate navigation

## Run

1. Extract the ZIP into a new folder.
2. Open `BTP_Wall_Voice_Integrated` and activate your existing environment.
3. If needed: `python -m pip install -r requirements.txt`.
4. Run `python app.py` (or `run_app.bat`).
5. Open http://localhost:5000 in Chrome/Edge and press Ctrl+F5.

Keep existing recorded routes: while both apps are stopped, copy your existing
`data` folder into this extracted application folder. Alternatively use the
teammate's existing route export/import buttons. The attached source ZIP did
not contain recorded route data.

## Exact merge scope

Base: `demoBTP(1).zip`. Detection source: `BTP_Wall_Optimized_V2.zip`.
The V2 obstacle service, wall service, wall-feedback state machine, `/detect`
route, adaptive camera loop, model weights and detector helper scripts were
copied into the base. The teammate's `DirectionalAvoidance` service and its
test were removed. Detection constants/settings already matched V2.

Only two requested behavior changes were made on top of V2:

1. FIFO speech: the V2 obstacle and wall cue generators both submit their cues
   instead of one overwriting the other. The shared browser scheduler handles
   navigation and detection without priority, interruption or timed expiry.
   It adds no fallback obstacle messages. Already accepted messages are retained
   through automatic scene changes; each distinct message plays in full. Identical
   copies submitted while the same message is waiting/playing are merged. Explicit
   user stop actions can clear waiting messages but never cut the active sentence.
2. `Stop. Wall ahead.` requires a confirmed full-view wall. Defaults: wall pixels
   cover at least 85% of the entire image; each left/centre/right region has at least
   80% wall coverage; existing central-wall geometry must also pass; the condition
   persists for at least 0.35 seconds over at least two fresh observations. Smaller
   central wall regions may produce the original V2 caution, but cannot produce
   the wall STOP cue. Loss of full-view evidence removes the STOP state immediately.

85% permits small segmentation gaps and a narrow floor/ceiling border; it does
not mean a literal 100% pixel-perfect wall mask. These image-space thresholds
need testing with your camera angle. They are not a measured distance.

The source navigation algorithms, natural landmarks, AprilTags, route database,
recording/editing/import/export backend, template, CSS and developer controls
remain byte-identical. `test_app.js` only changes audio submission: removes
priority/hold explanations and automatic cancellation of already queued speech.
Navigation's destination selection, route calculation and recognition logic are
unchanged. No Wi-Fi code or legacy V2 map UI was imported.

## Validation

- 84 Python tests passed, including five full-view STOP cases and simultaneous
  obstacle/wall cue delivery.
- Eight FIFO audio scenarios passed; adaptive capture and natural navigation
  frontend test suites passed; all JavaScript files passed syntax checking.
- Actual bundled YOLO + SegFormer ran through the real Flask `/detect` endpoint;
  warm requests on a synthetic frame took about 274–289 ms in this environment.
- The running-app interface test passed: recording, data editing, forward/reverse
  previews, camera lifecycle, synthetic AprilTag progression, speech and arrival.
- Model weights and detector inference methods match the V2 source. A preservation
  report is in `tests/exact_merge_manifest.json`; runtime details are in
  `tests/exact_merge_runtime.json`.

The included old voice-frontend mock test targets the legacy navigation.js flow,
which is not loaded by this app; its inherited failure on “A three hundred one”
is also present before this merge. Saved-destination voice matching is covered
by the current route/backend tests. Real microphone, webcam and corridor behavior
still require your device.
