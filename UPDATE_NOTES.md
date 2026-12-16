> Detection/audio sections below describe the teammate's earlier version.
> The current merge restores the V2 detectors and uses FIFO speech.
> See START_HERE_MERGE.md for the current behavior.

# Speech and small-space update

## Keep the routes you have already recorded

Stop the old app. Extract this ZIP into a new folder, then **copy the old app's
`data` folder into the new `BTP_Wall_Voice_Integrated` folder** before starting it.
The database format has not changed. Do not delete or overwrite your old data.
Alternatively, use Download route backup in the old app, then Import backup in
the new one. Backups include landmark photos.

Run `python app.py` (or `run_app.bat`) and refresh the browser with **Ctrl+F5**.

## What changed

- Start navigation immediately says "Starting navigation. Finding your location."
- Once localisation and obstacle checks permit movement, forward, left, right
  and turnaround instructions are spoken. Fresh unchanged movement guidance is
  repeated after 12 seconds; Repeat instruction is still available.
- "Finding your location", pause explanations and "Destination reached" are
  status messages. They no longer remain blocked behind a persistent hazard.
  Urgent obstacle speech still interrupts first.
- During a hazard pause, the app can explain the next route direction without
  telling you to walk into the detected obstruction.
- A Test voice button makes browser speech easy to check.
- Left/right obstacle advice now combines detected objects and wall/floor
  segmentation. A side suggestion requires consistently visible connected floor,
  little wall on that side, and no detected object bounding box blocking it.
  Close central obstacles and blocked passages produce "Stop". Lack of reliable
  side evidence produces a caution instead of a guessed sidestep.
- Multiple reference photos at the **same checkpoint and exact facing direction**
  now support one another. Previously, separate photo IDs could compete and
  cause a false ambiguity. Different places/directions still compete normally.
- Live landmark results show matches, inliers and an ambiguity explanation.

## Two-room / cluttered-house test

1. Use a distinctive fixed feature at each doorway: a sign, poster or textured
   door feature. Avoid using the same generic wall, chair or background for two
   different checkpoints.
2. Save 2–4 photos for each checkpoint/facing direction from the distances and
   small viewing angles you will actually use. Keep their Facing selection the
   same. Capture separate opposite-direction views for the return journey.
3. Put a mapped AprilTag at each doorway or turn where similar rooms make visual
   matching ambiguous. IDs may be in any order.
4. First test the route with Obstacle + wall detection unchecked. Confirm start,
   each direction and arrival speech. Then enable detection and test the same
   route. This helps distinguish a localisation failure from a legitimate hazard
   pause. Inspect the Live results and Audio fields.
5. Keep the webcam at roughly the recorded height and angle, with some nearby
   floor visible for obstacle side assessment. Change lighting/angle gradually
   and add references where matches fail.

This update does not weaken landmark confidence thresholds or claim to solve
room ambiguity from distance alone. Image-space floor evidence is not a measured
body-width clearance or a guarantee that an unobserved obstacle is absent. Real
short-space testing is still needed with the laptop and its actual camera.
