"""Run actual YOLO + SegFormer requests without a webcam; no downloads needed.

python scripts/benchmark_detection.py --image corridor.jpg --runs 10
Omit --image for a synthetic runtime smoke test, NOT an accuracy evaluation.
"""
import argparse
import io
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cv2
import numpy as np
from app import app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image')
    parser.add_argument('--runs', type=int, default=10)
    args = parser.parse_args()
    if args.runs < 2:
        parser.error('--runs must be at least 2 (first request is warm-up)')
    frame = cv2.imread(args.image) if args.image else np.random.default_rng(8).integers(0, 256, (480, 640, 3), dtype=np.uint8)
    if frame is None:
        parser.error('Could not read image')
    h, w = frame.shape[:2]
    frame = cv2.resize(frame, (640, max(1, round(h * 640 / w))))
    encoded = cv2.imencode('.jpg', frame)[1].tobytes()
    client = app.test_client()
    records = []
    for i in range(args.runs):
        start = time.perf_counter()
        response = client.post('/detect', data={'frame': (io.BytesIO(encoded), 'frame.jpg'), 'stream_id': 'benchmark'})
        elapsed = (time.perf_counter() - start) * 1000
        result = response.get_json()
        if response.status_code != 200 or not result['wall']['available']:
            raise RuntimeError(result)
        row = {'request': i + 1, 'total_ms': round(elapsed, 1), 'timings': result['timings'], 'device': result['wall']['device']}
        records.append(row)
        print(json.dumps(row))
    warm = [r['total_ms'] for r in records[1:]]
    print(json.dumps({'warm_median_ms': statistics.median(warm),
                      'warm_min_ms': min(warm), 'warm_max_ms': max(warm),
                      'note': 'Flask in-process requests; excludes browser and network latency. No accuracy claim.'}))


if __name__ == '__main__':
    main()
