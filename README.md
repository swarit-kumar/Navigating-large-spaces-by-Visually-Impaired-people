# Indoor Navigation Web App

This repo is a modular Flask web app for the BTech project **Indoor Navigation for the Visually Impaired**.
It currently includes:
- localization demo endpoint
- obstacle detection using YOLOv8
- browser webcam capture
- browser speech alerts for the professor demo

## Current module split
- `routes/` for Flask API endpoints
- `services/` for module logic
- `static/js/` for frontend logic
- `templates/` for HTML
- `docs/` for integration contracts

## Run locally
```bash
pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5000`.

## Notes
- `GET /location` currently uses `netsh wlan show interfaces`, so it is Windows-focused.
- Obstacle detection loads `yolov8n.pt`. You can keep the weight file in `models/` or rely on Ultralytics to fetch it.
- The current frontend is intentionally simple to make team integration easier.

## Suggested workflow
- keep `main` stable
- each teammate works in a feature branch
- merge only tested code into `main`

Suggested branches:
- `feature/obstacle-detection`
- `feature/localization`
- `feature/navigation`
- `feature/frontend-integration`
