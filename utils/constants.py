USEFUL_CLASSES = [0, 56, 57, 59, 60, 24, 26, 28, 62, 63, 39, 41]

# Legacy Wi-Fi map kept only as fallback/reference
LOCATION_MAP = {
    '30:8b:b2:61:de:0b': 'lift area',
    '6c:31:0e:56:e1:2b': 'A 401',
    '40:01:7a:53:96:8b': 'A 405',
    'f8:0b:cb:f3:88:0b': 'A 409',
    '40:01:7a:53:97:2b': 'A 411',
}

# AprilTag ID -> mapped hallway / room / faculty name
APRILTAG_TAG_MAP = {
    0: {"name": "T0", "hall_x_m": "Discussion Room 2", "location": "Discussion Room 2"},
    1: {"name": "T1", "hall_x_m": "Discussion Room 1", "location": "Discussion Room 1"},
    2: {"name": "T2", "hall_x_m": "Sonal Keshwani", "location": "Sonal Keshwani"},
    3: {"name": "T3", "hall_x_m": "Richa Gupta", "location": "Richa Gupta"},
    4: {"name": "T4", "hall_x_m": "A407", "location": "A407"},
    5: {"name": "T5", "hall_x_m": "A412", "location": "A412"},
    6: {"name": "T6", "hall_x_m": "Hall Gateway", "location": "Hall Gateway"},
    7: {"name": "T7", "hall_x_m": "Rajiv Ratan Shah", "location": "Rajiv Ratan Shah"},
    8: {"name": "T8", "hall_x_m": "Binu Ann Joseph", "location": "Binu Ann Joseph"},
    9: {"name": "T9", "hall_x_m": "Hallway Start", "location": "Hallway Start"},
}