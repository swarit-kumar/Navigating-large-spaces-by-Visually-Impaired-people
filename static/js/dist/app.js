"use strict";
// ─── Types ───────────────────────────────────────────────────────────────────
// ─── App IIFE ─────────────────────────────────────────────────────────────────
(function () {
    // ── DOM refs ────────────────────────────────────────────────────────────
    const overlay = document.getElementById('startOverlay');
    const appShell = document.getElementById('appShell');
    const statusMsg = document.getElementById('statusMsg');
    const statusText = document.getElementById('statusText');
    const locationValue = document.getElementById('locationValue');
    const localizationState = document.getElementById('localizationState');
    const tagIdValue = document.getElementById('tagIdValue');
    const anchorValue = document.getElementById('anchorValue');
    const visibleTagsValue = document.getElementById('visibleTagsValue');
    const rangeValue = document.getElementById('rangeValue');
    const forwardValue = document.getElementById('forwardValue');
    const lateralValue = document.getElementById('lateralValue');
    const yawValue = document.getElementById('yawValue');
    const wifiScannerState = document.getElementById('wifiScannerState');
    const wifiPredictionValue = document.getElementById('wifiPredictionValue');
    const wifiCoordinateValue = document.getElementById('wifiCoordinateValue');
    const wifiMatchedValue = document.getElementById('wifiMatchedValue');
    const wifiNetworksValue = document.getElementById('wifiNetworksValue');
    const wifiUpdatedValue = document.getElementById('wifiUpdatedValue');
    const wifiSignalsValue = document.getElementById('wifiSignalsValue');
    const wifiErrorValue = document.getElementById('wifiErrorValue');
    const systemState = document.getElementById('systemState');
    const detectionValue = document.getElementById('detectionValue');
    const inferenceValue = document.getElementById('inferenceValue');
    const speechValue = document.getElementById('speechValue');
    const personCountValue = document.getElementById('personCountValue');
    const crowdLevelValue = document.getElementById('crowdLevelValue');
    const objectsList = document.getElementById('objectsList');
    const video = document.getElementById('video');
    const canvas = document.getElementById('captureCanvas');
    const localizationCanvas = document.getElementById('localizationCanvas');
    const cameraSelect = document.getElementById('cameraSelect');
    const refreshCamerasBtn = document.getElementById('refreshCamerasBtn');
    const startDetectionBtn = document.getElementById('startDetectionBtn');
    const stopDetectionBtn = document.getElementById('stopDetectionBtn');
    // ── Speech state ─────────────────────────────────────────────────────────
    let lastSpokenText = '';
    let isSpeakingNow = false;
    // ── Helpers ───────────────────────────────────────────────────────────────
    function speak(message, force = false) {
        if (!('speechSynthesis' in window) || !message)
            return;
        const sameMessage = message === lastSpokenText;
        if (!force) {
            if (isSpeakingNow)
                return;
            if (sameMessage)
                return;
        }
        speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(message);
        utterance.lang = 'en-IN';
        utterance.rate = 0.95;
        utterance.onstart = () => { isSpeakingNow = true; };
        utterance.onend = () => { isSpeakingNow = false; };
        utterance.onerror = () => { isSpeakingNow = false; };
        speechSynthesis.speak(utterance);
        lastSpokenText = message;
        speechValue.textContent = message;
        statusText.textContent = message;
    }
    function updateLocalizationUI(data) {
        var _a;
        localizationState.textContent = data.status || 'NO_TAG';
        locationValue.textContent = data.location_text || 'No AprilTag detected yet.';
        tagIdValue.textContent = data.best_tag_id != null ? String(data.best_tag_id) : '--';
        anchorValue.textContent = data.anchor_name || '--';
        visibleTagsValue.textContent = ((_a = data.visible_tags) !== null && _a !== void 0 ? _a : 0).toString();
        rangeValue.textContent = data.range_m != null ? `${data.range_m} m` : '--';
        forwardValue.textContent = data.z_forward_m != null ? `${data.z_forward_m} m` : '--';
        lateralValue.textContent = data.x_lateral_m != null ? `${data.x_lateral_m} m` : '--';
        yawValue.textContent = data.yaw_deg != null ? `${data.yaw_deg}°` : '--';
    }
    function updateWifiUI(data) {
        var _a, _b, _c, _d;
        wifiScannerState.textContent = data.scanner_state || 'Idle';
        wifiPredictionValue.textContent = data.predicted_location || 'Waiting for scan...';
        wifiCoordinateValue.textContent = data.predicted_coordinate || '--';
        wifiMatchedValue.textContent = `${(_a = data.matched_features) !== null && _a !== void 0 ? _a : 0}/${(_b = data.total_model_features) !== null && _b !== void 0 ? _b : 0}`;
        wifiNetworksValue.textContent = `${(_c = data.visible_networks) !== null && _c !== void 0 ? _c : 0}`;
        wifiUpdatedValue.textContent = data.last_updated || '--';
        const signals = (_d = data.signals) !== null && _d !== void 0 ? _d : {};
        const preview = Object.entries(signals)
            .map(([k, v]) => `${k}: ${v} dBm`)
            .join(' | ');
        wifiSignalsValue.textContent = preview || '--';
        wifiErrorValue.textContent = data.last_error || '--';
    }
    // ── Initialization ────────────────────────────────────────────────────────
    async function initializeApp() {
        overlay.style.display = 'none';
        appShell.classList.remove('hidden');
        speak('Starting indoor navigation demo.', true);
        statusMsg.textContent = 'Please wait while we get your camera ready.';
        if (navigator.vibrate) {
            navigator.vibrate([200, 100, 200]);
        }
        await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        await window.obstacleApi.listCameras(cameraSelect);
        await window.obstacleApi.startCamera(video, cameraSelect);
        const location = await window.localizationApi.fetchLocation();
        locationValue.textContent = location;
        if (window.wifiApi) {
            window.wifiApi.fetchStatus({
                onResult: updateWifiUI,
                onError: () => {
                    wifiScannerState.textContent = 'Error';
                    wifiErrorValue.textContent = 'Could not read Wi-Fi status';
                },
            });
        }
        statusMsg.textContent = 'Camera is ready. Start detection to run obstacle sensing, AprilTag localization, and continuous Wi-Fi fingerprinting.';
        speak('Camera is ready. Start detection when you want.', true);
    }
    // ── Event listeners ───────────────────────────────────────────────────────
    overlay.addEventListener('click', initializeApp, { once: true });
    overlay.addEventListener('touchstart', initializeApp, { once: true });
    refreshCamerasBtn.addEventListener('click', async () => {
        await window.obstacleApi.listCameras(cameraSelect);
        await window.obstacleApi.startCamera(video, cameraSelect);
    });
    cameraSelect.addEventListener('change', async () => {
        window.obstacleApi.selectedDeviceId = cameraSelect.value;
        await window.obstacleApi.startCamera(video, cameraSelect);
    });
    startDetectionBtn.addEventListener('click', () => {
        window.obstacleApi.startDetectionLoop(video, canvas, {
            onStart: () => { systemState.textContent = 'Live Detection Running'; },
            onDetecting: () => { systemState.textContent = 'Detecting'; },
            onResult: (data) => {
                var _a, _b;
                detectionValue.textContent = data.status_text || 'Scanning...';
                inferenceValue.textContent = data.inference_ms ? `${data.inference_ms} ms` : '--';
                personCountValue.textContent = ((_a = data.person_count) !== null && _a !== void 0 ? _a : 0).toString();
                crowdLevelValue.textContent = data.crowd_level || 'CLEAR';
                window.obstacleApi.renderObjects(objectsList, (_b = data.all_objects) !== null && _b !== void 0 ? _b : []);
                if (data.should_speak && data.speech_text) {
                    speak(data.speech_text);
                }
            },
            onError: () => { systemState.textContent = 'Detection Error'; },
            onStop: () => { systemState.textContent = 'Detection Stopped'; },
        }, { startBtn: startDetectionBtn, stopBtn: stopDetectionBtn });
        window.localizationApi.startLocalizationLoop(video, localizationCanvas, {
            onStart: () => { localizationState.textContent = 'Starting'; },
            onResult: (data) => {
                updateLocalizationUI(data);
                if (data.should_announce && data.narration_text) {
                    speak(data.narration_text, true);
                }
            },
            onError: () => { localizationState.textContent = 'Localization Error'; },
            onStop: () => { localizationState.textContent = 'Stopped'; },
        });
        if (window.wifiApi) {
            window.wifiApi.startWifiLoop({
                onStart: () => { wifiScannerState.textContent = 'Starting'; },
                onResult: updateWifiUI,
                onError: () => {
                    wifiScannerState.textContent = 'Error';
                    wifiErrorValue.textContent = 'Could not update Wi-Fi fingerprinting.';
                },
                onStop: () => { wifiScannerState.textContent = 'Stopped'; },
            });
        }
    });
    stopDetectionBtn.addEventListener('click', () => {
        window.obstacleApi.stopDetectionLoop({ onStop: () => { systemState.textContent = 'Detection Stopped'; } }, { startBtn: startDetectionBtn, stopBtn: stopDetectionBtn });
        window.localizationApi.stopLocalizationLoop({
            onStop: () => { localizationState.textContent = 'Stopped'; },
        });
        if (window.wifiApi) {
            window.wifiApi.stopWifiLoop({
                onStop: () => { wifiScannerState.textContent = 'Stopped'; },
            });
        }
    });
})();
