import platform
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import joblib
import pandas as pd

from config import Config


class WifiFingerprintingService:
    """Background Wi-Fi scanner + KNN predictor.

    This service is Windows-first because it relies on `netsh wlan show networks mode=bssid`.
    It keeps scanning in the background while the Flask app is running and exposes the latest
    prediction to the UI through a lightweight status endpoint.
    """

    LOCATION_NAMES = {
        "0,0": "Corridor starting",
        "0,1": "Binu Mam office",
        "0,2": "A402",
        "0,3": "Discussion near AID Lab",
        "0,4": "After discussion near AID Lab",
        "0,5": "A404",
        "0,6": "A405 and A406",
        "0,7": "A406",
        "0,8": "MIDAS Lab gate",
        "0,9": "A407",
        "0,10": "A408",
        "0,11": "After A409",
        "0,12": "Front of PhD discussion",
        "0,13": "Before A410",
        "0,14": "After A411",
        "0,15": "Before A412",
    }

    def __init__(self):
        self.model_path = Path(Config.WIFI_MODEL_PATH)
        self.columns_path = Path(Config.WIFI_COLUMNS_PATH)
        self.poll_seconds = max(2.0, float(Config.WIFI_POLL_SECONDS))
        self.scans_per_prediction = max(1, int(Config.WIFI_LIVE_SCANS_PER_PREDICTION))
        self.scan_pause_seconds = max(0.1, float(Config.WIFI_SCAN_PAUSE_SECONDS))
        self.default_signal_dbm = int(Config.WIFI_DEFAULT_SIGNAL_DBM)
        self.platform_name = platform.system().lower()

        self.model = None
        self.columns = []
        self.supported = self.platform_name == 'windows'
        self.running = False
        self.thread = None
        self.lock = threading.Lock()

        self.state = {
            'scanner_state': 'INITIALIZING',
            'predicted_coordinate': None,
            'predicted_location': 'Waiting for Wi-Fi scan...',
            'matched_features': 0,
            'total_model_features': 0,
            'visible_networks': 0,
            'last_updated': None,
            'last_error': None,
            'signals': {},
        }

        self._load_assets()
        if self.model is not None and self.supported:
            self.start()
        elif self.model is not None and not self.supported:
            with self.lock:
                self.state['scanner_state'] = 'UNSUPPORTED_OS'
                self.state['predicted_location'] = 'Wi-Fi fingerprinting currently supports Windows netsh scanning only.'

    def _load_assets(self):
        try:
            self.model = joblib.load(self.model_path)
            self.columns = joblib.load(self.columns_path)
            self.state['total_model_features'] = len(self.columns)
        except Exception as exc:
            with self.lock:
                self.state['scanner_state'] = 'MODEL_ERROR'
                self.state['last_error'] = f'Could not load Wi-Fi model assets: {exc}'
                self.state['predicted_location'] = 'Wi-Fi model assets missing or unreadable.'
            self.model = None
            self.columns = []

    def start(self):
        if self.running or self.model is None or not self.supported:
            return
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        self.thread = None

    def _loop(self):
        while self.running:
            self._single_update()
            slept = 0.0
            while self.running and slept < self.poll_seconds:
                time.sleep(0.2)
                slept += 0.2

    def _single_update(self):
        with self.lock:
            self.state['scanner_state'] = 'SCANNING'
            self.state['last_error'] = None

        try:
            averaged_signals = self._average_multiple_scans(self.scans_per_prediction)
            prediction = self._predict(averaged_signals)

            now_str = datetime.now().strftime('%H:%M:%S')
            with self.lock:
                self.state.update({
                    'scanner_state': 'RUNNING',
                    'predicted_coordinate': prediction['coordinate'],
                    'predicted_location': prediction['location'],
                    'matched_features': prediction['matched_features'],
                    'visible_networks': len(averaged_signals),
                    'last_updated': now_str,
                    'signals': prediction['signals_preview'],
                    'last_error': None,
                })
        except Exception as exc:
            with self.lock:
                self.state['scanner_state'] = 'ERROR'
                self.state['last_error'] = str(exc)
                self.state['predicted_location'] = 'Wi-Fi prediction failed.'

    def _scan_wifi_once(self):
        if not self.supported:
            raise RuntimeError('Wi-Fi scanning is only supported on Windows in this build.')

        cmd = ['netsh', 'wlan', 'show', 'networks', 'mode=bssid']
        result = subprocess.check_output(cmd, stderr=subprocess.STDOUT).decode('utf-8', errors='ignore')

        signals = {}
        lines = result.splitlines()
        current_ssid = None

        for raw in lines:
            line = raw.strip()
            if line.startswith('SSID') and 'BSSID' not in line:
                parts = line.split(':', 1)
                if len(parts) > 1:
                    current_ssid = parts[1].strip()
            elif 'Signal' in line and current_ssid:
                try:
                    strength = int(line.split(':', 1)[1].strip().replace('%', ''))
                    dbm = round((strength / 2) - 100)
                    signals[current_ssid] = dbm
                except Exception:
                    continue

        return signals

    def _average_multiple_scans(self, num_scans):
        scans = []
        for _ in range(num_scans):
            scans.append(self._scan_wifi_once())
            time.sleep(self.scan_pause_seconds)

        all_ssids = set()
        for scan in scans:
            all_ssids.update(scan.keys())

        averaged = {}
        for ssid in all_ssids:
            vals = [scan[ssid] for scan in scans if ssid in scan]
            if vals:
                averaged[ssid] = round(sum(vals) / len(vals))
        return averaged

    def _predict(self, live_signals):
        row = {col: self.default_signal_dbm for col in self.columns}
        matched_features = 0

        for ssid, signal in live_signals.items():
            if ssid in row:
                row[ssid] = signal
                matched_features += 1

        X_live = pd.DataFrame([row])
        pred = self.model.predict(X_live)[0]
        place_name = self.LOCATION_NAMES.get(pred, 'Unknown location')

        preview = dict(sorted(live_signals.items(), key=lambda item: item[1], reverse=True)[:5])
        return {
            'coordinate': pred,
            'location': place_name,
            'matched_features': matched_features,
            'signals_preview': preview,
        }

    def get_status(self):
        with self.lock:
            return dict(self.state)
