> **6 October 2026 update:** Read [START_HERE_WALL_UPDATE.md](START_HERE_WALL_UPDATE.md) for the current capture loop, time-based decisions, speech policy, validation and run instructions. The earlier implementation notes below describe the baseline.

# Wall Detection Integration

This document describes the retained camera-based wall detection. For current navigation and startup, see START_HERE_NATURAL_LANDMARKS.md.

## Implemented methods

### 1. Wall-mounted object heuristic (professor-suggested approach)
The existing YOLOv8n inference now also asks for COCO class `clock` while continuing to detect the project's existing obstacle classes. `tv` was already present in the obstacle class set.

A detected **clock** or **TV** is recorded as a **wall-mounted-object cue**. The cue stores class, direction (LEFT/CENTER/RIGHT), confidence, area, and bounding box. This is intentionally treated as *supporting evidence* rather than proof that the path is blocked, because these objects can sometimes be freestanding.

### 2. Direct wall/floor segmentation with SegFormer-B0
A new `services/wall_service.py` uses:

`nvidia/segformer-b0-finetuned-ade-512-512`

The ADE20K model directly provides semantic labels including `wall` and `floor`. The service creates wall and floor masks, analyses the centre walking region, estimates the wall-floor boundary, and distinguishes a normal corridor side wall from a wall entering the user's forward path.

The wall decision is temporally smoothed over multiple frames.

### 3. Fusion
If a wall-mounted object agrees with the direction of a SegFormer wall, it boosts the fused wall score. A wall-mounted object by itself is displayed as **Possible wall (object cue)** but does not generate a blocking-wall safety instruction.

### 4. Audio priority
When SegFormer reports a stable blocking wall, wall audio takes priority over ordinary obstacle speech. Examples:

- `Wall ahead.`
- `Wall ahead. Slow down.`
- `Stop. Wall ahead.`

The existing obstacle system is otherwise unchanged.

### 5. Demo UI
The existing Live Result panel now also shows:

- Wall State
- Method/source
- Direction
- Proximity
- Wall Score
- Wall-mounted Cue
- SegFormer status
- Wall inference time
- SegFormer preview (red = wall, green = floor)

## First-time setup

```bash
pip install -r requirements.txt
```

SegFormer is downloaded automatically the first time wall detection runs. For a professor demo, download it once beforehand so the demo does not depend on internet:

```bash
python scripts/download_wall_model.py
```

Then run normally:

```bash
python app.py
```

Open:

`http://127.0.0.1:5000`

## Files added

- `services/wall_service.py`
- `scripts/download_wall_model.py`
- `tests/test_wall_service_logic.py`
- `WALL_DETECTION_IMPLEMENTATION.md`

## Existing files minimally modified

- `services/obstacle_service.py` — reuses the same frame and same YOLO pass for wall-object cues and invokes wall segmentation.
- `utils/constants.py` — adds wall-mounted YOLO class IDs.
- `config.py` — adds wall thresholds/model settings.
- `requirements.txt` — adds Hugging Face Transformers/Safetensors.
- `templates/index.html`, `static/js/app.js`, `static/js/obstacle.js`, `static/css/style.css` — display wall results and prevent overlapping heavy inference requests.

## Tuning

The defaults are intentionally conservative for corridor use. If your camera angle/building differs, the main thresholds can be changed by environment variables in `config.py`, especially:

- `WALL_CENTER_MIN_RATIO`
- `WALL_BOUNDARY_MIN_COLUMNS`
- `WALL_BOUNDARY_MIN_Y`
- `WALL_AHEAD_SCORE_THRESHOLD`
- `WALL_SIDE_CLOSE_RATIO`
- `WALL_SEGMENTATION_SIZE`

Do not tune using only one corridor. Test blank end walls, long open corridors, doors, windows/glass, people occluding walls, and different lighting.
