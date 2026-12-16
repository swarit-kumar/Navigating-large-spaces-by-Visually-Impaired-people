# Navigation integration

See ../START_HERE_NATURAL_LANDMARKS.md. The former fixed floor-map endpoints have been retired.

GET /navigation/search searches configured destinations; voice=1 uses exact normalized matches and returns ambiguity rather than guessing.
POST /natural/destination accepts {"type":"node","id":"A301"}, or type area/tag. DELETE clears the route.
POST /localize analyzes the same frame with AprilTag and natural landmark detectors; its hybrid and natural_navigation fields carry corrected location and guidance.
GET /natural/status returns configuration, last-known localization and guidance. POST /natural/reload reloads configuration/photos and resets sessions.
POST /detect retains the original wall/object API.
