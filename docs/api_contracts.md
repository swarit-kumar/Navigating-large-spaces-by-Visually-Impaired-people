# API Contracts

## GET /location
Returns:
```json
{ "location": "A 401" }
```

## POST /detect
Request: multipart/form-data with a `frame` image field.

Returns:
```json
{
  "status_text": "chair | CENTER | HIGH | STOP",
  "best_obstacle": {
    "type": "chair",
    "direction": "CENTER",
    "risk": "HIGH",
    "action": "STOP",
    "confidence": 0.82,
    "area_ratio": 0.1412
  },
  "all_objects": [
    {
      "type": "chair",
      "direction": "CENTER",
      "risk": "HIGH",
      "confidence": 0.82,
      "area_ratio": 0.1412,
      "bbox": [30, 50, 210, 330]
    }
  ],
  "speech_text": "Stop. chair ahead in the center.",
  "should_speak": true,
  "inference_ms": 78.6
}
```
