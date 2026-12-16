# Agreed scope and validation

| Agreed item | Implementation |
| --- | --- |
| Single floor; remove bottom map | Active UI has no map, floor selector or floor transition. New data accepts only a single floor. |
| Minimal input for areas, tags, natural landmarks and destinations | Record Path plus Saved data forms; names can be automatic; visible tag button; webcam photos and image upload. |
| Walk a path and store it | Persistent start/save/undo/finish/resume recording workflow. Turns are explicitly entered; walking geometry is not inferred from the webcam. |
| Store and reuse data | SQLite stores layouts, graph, tags, photos, aliases and recordings. Navigation reads the active saved layout. |
| Bidirectional graph with turns | Bidirectional connections with recorded bearings; incoming/outgoing directions yield forward/left/right/turnaround instructions. |
| Direction-specific natural landmarks | Multiple labelled views per checkpoint, each with a facing direction. |
| Assume forward at startup; no two-distinct-tag requirement | Forward along initial route if orientation is unknown; directional views override that assumption. Repeated frames of one mapped tag confirm position. |
| AprilTags improve localisation | Confirmed mapped tags correct checkpoint location; HOLD/unknown tags cannot establish a new position or arrival. |
| Obstacle detection works with navigation | Original obstacle/wall models retained; shared speech scheduler, urgent preemption, ordinary fairness and stale-message cancellation. |
| Easy test workflow | Record Path → Saved data → Navigate, route preview, Stop, Repeat, camera selection, optional localisation-only mode. |
| No test-layout bias | New database starts empty; tag IDs never determine connectivity. Separate named layouts and backup/import are available. |
| U and zigzag support | Tested forward and reverse with computed turns, plus straight paths and on-the-spot reversals. |
| Deliver one runnable ZIP | Source, model files, requirements, Windows launcher and main README included. |

## Checks performed for this release

- 84 Python tests passed, including side-guidance evidence checks and multi-photo landmark grouping.
- 16 shared audio tests cover ordinary/urgent warnings, fairness, stale frames,
  changed routes, cancelled messages, speech errors and localisation-only mode.
- Interface contract test runs the shipped JavaScript against a DOM implementation
  and real Flask endpoints/SQLite. It records and edits a U route, checks forward
  and reverse previews, supplies generated AprilTag images through a controlled
  camera, advances through checkpoints, captures speech requests, confirms arrival,
  and stops camera/navigation. Media capture and speech output are substitutes;
  actual AprilTag decoding runs in the app.
- Real ORB reference matching and real AprilTag decoding tested independently.
- Actual `/detect` endpoint loaded the bundled models and returned HTTP 200 for
  cold and warm frames; the wall source reported SEGFORMER.
- Application page and data endpoints loaded successfully; JavaScript syntax
  checked. ZIP integrity is checked before delivery.

## Limits of verification

A rendered browser check could not run in this environment. Physical webcam
view, browser voices/microphone permissions, real landmark accuracy and corridor
walking have not been tested on the user's laptop. These are the next empirical
tests; no synthetic route or photo is installed as the user's actual layout.

The main README is the current operating guide. Historical notes under
`docs/legacy` describe older versions and do not define the current workflow.
