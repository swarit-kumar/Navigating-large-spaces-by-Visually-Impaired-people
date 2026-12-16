(function () {
    const overlay = document.getElementById('startOverlay');
    const localizationScreen = document.getElementById('localizationScreen');
    const localizationVideo = document.getElementById('localizationVideo');
    const localizationMessage = document.getElementById('localizationMessage');
    const localizationSubMessage = document.getElementById('localizationSubMessage');
    const appShell = document.getElementById('appShell');
    const destinationScreen = document.getElementById('destinationScreen');
    const destinationMicBtn = document.getElementById('destinationMicBtn');
    const destinationMicImage = document.getElementById('destinationMicImage');
    const destinationSpeechStatus = document.getElementById('destinationSpeechStatus');
    const statusMsg = document.getElementById('statusMsg');
    const statusText = document.getElementById('statusText');
    const currentLocationBanner = document.getElementById('currentLocationBanner');

    const locationValue = document.getElementById('locationValue');
    const localizationState = document.getElementById('localizationState');
    const tagIdValue = document.getElementById('tagIdValue');
    const anchorValue = document.getElementById('anchorValue');
    const visibleTagsValue = document.getElementById('visibleTagsValue');
    const rangeValue = document.getElementById('rangeValue');
    const forwardValue = document.getElementById('forwardValue');
    const lateralValue = document.getElementById('lateralValue');
    const yawValue = document.getElementById('yawValue');


    const systemState = document.getElementById('systemState');
    const detectionValue = document.getElementById('detectionValue');
    const inferenceValue = document.getElementById('inferenceValue');
    const speechValue = document.getElementById('speechValue');
    const personCountValue = document.getElementById('personCountValue');
    const crowdLevelValue = document.getElementById('crowdLevelValue');
    const wallStateValue = document.getElementById('wallStateValue');
    const wallSourceValue = document.getElementById('wallSourceValue');
    const wallDirectionValue = document.getElementById('wallDirectionValue');
    const wallProximityValue = document.getElementById('wallProximityValue');
    const wallScoreValue = document.getElementById('wallScoreValue');
    const wallObjectCueValue = document.getElementById('wallObjectCueValue');
    const wallModelValue = document.getElementById('wallModelValue');
    const wallInferenceValue = document.getElementById('wallInferenceValue');
    const wallPreviewWrap = document.getElementById('wallPreviewWrap');
    const wallPreview = document.getElementById('wallPreview');
    const objectsList = document.getElementById('objectsList');

    const video = document.getElementById('video');
    const canvas = document.getElementById('captureCanvas');
    const localizationCanvas = document.getElementById('localizationCanvas');
    const cameraSelect = document.getElementById('cameraSelect');
    const refreshCamerasBtn = document.getElementById('refreshCamerasBtn');
    const startDetectionBtn = document.getElementById('startDetectionBtn');
    const stopDetectionBtn = document.getElementById('stopDetectionBtn');

    let lastSpokenText = '';
    let isSpeakingNow = false;
    let locationResolved = false;
    let initializationStarted = false;
    let lastCandidateTag = null;
    let candidateCount = 0;

    let destinationPromptActive = false;
    let destinationPromptTimer = null;
    let destinationRecognition = null;
    let destinationListening = false;
    let destinationFlowFinished = false;
    const destinationPrompt = 'Please press at the center of your screen mic to tell your destination.';

    const settings = JSON.parse(document.getElementById('detectionSettings').textContent);
    window.obstacleApi.maxFps = settings.maxFps || 5;
    window.obstacleApi.maxFrameAgeMs = settings.maxFrameAgeMs || 2500;
    document.getElementById('detectionMaxFps').addEventListener('change', event => {
        const value = Math.max(1, Math.min(15, Number(event.target.value) || 5));
        event.target.value = value;
        window.obstacleApi.maxFps = value;
    });
    let lastDetectionResultAt = 0;
    function markDetectionStale() {
        wallStateValue.textContent = 'UNKNOWN — waiting for a fresh frame';
        wallPreviewWrap.classList.add('hidden');
        document.getElementById('processedFpsValue').textContent = '0 (stale)';
        window.feedbackAudio.invalidateDetection();
    }
    setInterval(() => {
        if (window.obstacleApi.isDetecting && lastDetectionResultAt &&
            performance.now() - lastDetectionResultAt > window.obstacleApi.maxFrameAgeMs) {
            markDetectionStale();
        }
    }, 500);

    function speak(message, force = false, onEnd = null, priority = 1, source = 'app') {
        window.feedbackAudio.say(message, {
            force, priority, source,
            onStart: () => { isSpeakingNow = true; },
            onEnd: completed => { isSpeakingNow = false; if (completed) onEnd?.(); },
        });
        if (message) {
            speechValue.textContent = message;
            statusText.textContent = message;
        }
    }

    function updateLocalizationUI(data) {
        localizationState.textContent = data.status || 'NO_TAG';
        locationValue.textContent = data.location_text || 'No AprilTag detected yet.';
        tagIdValue.textContent = data.best_tag_id ?? '--';
        anchorValue.textContent = data.anchor_name || '--';
        visibleTagsValue.textContent = (data.visible_tags ?? 0).toString();
        rangeValue.textContent = data.range_m != null ? `${data.range_m} m` : '--';
        forwardValue.textContent = data.z_forward_m != null ? `${data.z_forward_m} m` : '--';
        lateralValue.textContent = data.x_lateral_m != null ? `${data.x_lateral_m} m` : '--';
        yawValue.textContent = data.yaw_deg != null ? `${data.yaw_deg}°` : '--';
    }


    function updateWallUI(wall) {
        if (!wall) {
            wallStateValue.textContent = 'Waiting';
            return;
        }

        if (!wall.available || !wall.decision_known) wallStateValue.textContent = 'UNKNOWN — ' + (wall.model_state === 'READY' ? 'confirming visible path' : (wall.model_state || 'unavailable'));
        else if (wall.wall_ahead) wallStateValue.textContent = 'WALL AHEAD';
        else if (wall.side_close) wallStateValue.textContent = `WALL CLOSE ${wall.direction || ''}`.trim();
        else if (wall.object_inferred_wall) wallStateValue.textContent = 'Possible wall (object cue)';
        else wallStateValue.textContent = 'No blocking wall';

        wallSourceValue.textContent = wall.source || '--';
        wallDirectionValue.textContent = wall.direction || '--';
        wallProximityValue.textContent = wall.proximity || '--';
        wallScoreValue.textContent = wall.wall_score != null ? Number(wall.wall_score).toFixed(2) : '--';
        wallModelValue.textContent = wall.error ? `${wall.model_state}: ${wall.error}` : `${wall.model_state || '--'} (${wall.device || 'unknown device'})`;
        wallInferenceValue.textContent = wall.inference_ms != null ? `${wall.inference_ms} ms` : '--';

        const cues = wall.wall_object_cues || [];
        wallObjectCueValue.textContent = cues.length
            ? cues.map((c) => `${c.type} ${String(c.direction || '').toLowerCase()} (${c.confidence})`).join(' | ')
            : 'None';

        if (wall.preview_data_url) {
            wallPreview.src = wall.preview_data_url;
            wallPreviewWrap.classList.remove('hidden');
        } else {
            wallPreview.removeAttribute('src');
            wallPreviewWrap.classList.add('hidden');
        }
    }

    function updateDetectionUI(data) {
        lastDetectionResultAt = performance.now();
        window.feedbackAudio.updateDetection(data);
        const cm = data.client_metrics || {};
        document.getElementById('processedFpsValue').textContent = Number(cm.processed_fps || 0).toFixed(1);
        document.getElementById('frameAgeValue').textContent = `${Math.round(cm.frame_age_ms || 0)} ms`;
        const tm = data.timings || {};
        document.getElementById('detectionTimingValue').textContent =
            `YOLO ${tm.yolo_ms ?? '--'} / model ${tm.model_ms ?? '--'} / resize ${tm.resize_argmax_ms ?? '--'} / geometry ${tm.geometry_feedback_ms ?? '--'} / preview ${tm.preview_encode_ms ?? '--'} ms`;
        detectionValue.textContent = data.status_text || 'Scanning...';
        inferenceValue.textContent = data.inference_ms ? `${data.inference_ms} ms` : '--';
        personCountValue.textContent = (data.person_count ?? 0).toString();
        crowdLevelValue.textContent = data.crowd_level || 'CLEAR';
        window.obstacleApi.renderObjects(objectsList, data.all_objects || []);
        updateWallUI(data.wall);
        if (data.should_speak && data.speech_text) {
            speechValue.textContent = data.speech_text;
            statusText.textContent = data.speech_text;
        }
    }

    async function startCameraForLocalization() {
        // Use the same stream for the locating screen and the main dashboard.
        await window.obstacleApi.listCameras(cameraSelect);
        await window.obstacleApi.startCamera(localizationVideo, cameraSelect);
        video.srcObject = window.obstacleApi.stream;
        await video.play();
    }

    function startObstacleDetection() {
        // IMPORTANT: obstacle detection is intentionally started only after
        // AprilTag localization has been confirmed.
        window.obstacleApi.startDetectionLoop(
            video,
            canvas,
            {
                onStart: () => {
                    systemState.textContent = 'Scanning';
                    detectionValue.textContent = 'Obstacle detection running';
                },
                onDetecting: () => {
                    detectionValue.textContent = 'Detecting...';
                },
                onResult: updateDetectionUI,
            onStale: markDetectionStale,
                onError: () => { detectionValue.textContent = 'Detection Error'; },
                onStop: () => { detectionValue.textContent = 'Detection Stopped'; },
            },
            { startBtn: startDetectionBtn, stopBtn: stopDetectionBtn }
        );
    }

    function stopDestinationPromptLoop() {
        destinationPromptActive = false;
        window.feedbackAudio.cancelSource('destination-prompt');
        if (destinationPromptTimer) {
            clearTimeout(destinationPromptTimer);
            destinationPromptTimer = null;
        }
    }

    // All speech uses the same scheduler.
    function speakDestinationPromptOnce() {
        if (!destinationPromptActive || destinationListening || destinationFlowFinished) return;
        destinationSpeechStatus.textContent = destinationPrompt;
        speechValue.textContent = destinationPrompt;
        statusText.textContent = destinationPrompt;
        window.feedbackAudio.say(destinationPrompt, {
            source: 'destination-prompt', priority: 1, force: true,
            isValid: () => destinationPromptActive && !destinationListening && !destinationFlowFinished,
            onStart: () => { isSpeakingNow = true; },
            onEnd: completed => {
                isSpeakingNow = false;
                if (!completed || !destinationPromptActive || destinationListening || destinationFlowFinished) return;
                destinationPromptTimer = setTimeout(speakDestinationPromptOnce, 8000);
            },
        });
    }

    function startDestinationPromptLoop() {
        stopDestinationPromptLoop();
        destinationPromptActive = true;

        window.feedbackAudio.reset();

        destinationPromptTimer = setTimeout(() => {
            destinationPromptTimer = null;
            speakDestinationPromptOnce();
        }, 250);
    }

    function showDestinationScreen() {
        localizationScreen.classList.add('hidden');
        appShell.classList.add('hidden');
        destinationScreen.classList.remove('hidden');
        destinationFlowFinished = false;
        destinationListening = false;
        destinationMicBtn.classList.remove('listening');
        destinationSpeechStatus.textContent = destinationPrompt;

        // The user must explicitly press the central mic before browser speech
        // recognition is started. This also satisfies the mobile permission/user
        // gesture requirement of the Web Speech API.
        startDestinationPromptLoop();
    }

    function showNavigationInterface(locationText) {
        if (locationResolved) return;
        locationResolved = true;

        // AprilTag localization is complete. Stop sending localization frames;
        // obstacle detection still remains OFF until the destination is spoken.
        if (window.localizationApi) {
            window.localizationApi.stopLocalizationLoop({ onStop: () => {} });
        }

        currentLocationBanner.textContent = locationText;
        statusMsg.textContent = `Location acquired: ${locationText}. Waiting for destination.`;
        systemState.textContent = 'Waiting for destination';
        localizationState.textContent = 'LOCATION FOUND';

        localizationMessage.textContent = `Location found: ${locationText}`;
        localizationSubMessage.textContent = 'Waiting for your destination...';

        // Announce the location first. Once that announcement finishes, switch
        // to the plain microphone screen and start repeating the destination prompt.
        speak(`Your current location is ${locationText}.`, true, () => {
            if (!destinationFlowFinished) showDestinationScreen();
        });

        // Fallback for browsers where speech synthesis does not fire onend.
        setTimeout(() => {
            if (!destinationFlowFinished && destinationScreen.classList.contains('hidden')) {
                showDestinationScreen();
            }
        }, 3500);
    }

    function getSpeechRecognitionConstructor() {
        return window.SpeechRecognition || window.webkitSpeechRecognition || null;
    }

    function finishDestinationFlow(spokenDestination, alternatives = []) {
        const query = String(spokenDestination || '').trim();
        if (!query || destinationFlowFinished) return;
        destinationFlowFinished = true;
        stopDestinationPromptLoop();
        destinationListening = false;
        destinationMicBtn.classList.remove('listening');
        if (destinationRecognition) {
            try { destinationRecognition.stop(); } catch (_) {}
        }

        destinationSpeechStatus.textContent = `Destination heard: ${query}`;
        speak(`You said ${query}.`, true);

        // Let the navigation module resolve the spoken destination against the
        // existing destination search API. If it succeeds, open the normal system
        // and automatically build the route.
        setTimeout(async () => {
            const success = window.navigationApi && window.navigationApi.buildRouteFromSpeech
                ? await window.navigationApi.buildRouteFromSpeech(query, alternatives)
                : false;

            if (!success) {
                destinationFlowFinished = false;
                const reason = window.navigationApi?.getLastSpeechError?.() || 'I could not find that destination. Please try again.';
                destinationSpeechStatus.textContent = `${reason} (Heard: ${query})`;
                speak(reason, true, () => {
                    startDestinationPromptLoop();
                });
                return;
            }

            // Destination is understood. Now start the main navigation system and
            // only then enable obstacle detection.
            destinationScreen.classList.add('hidden');
            appShell.classList.remove('hidden');
            systemState.textContent = 'Navigation Ready';
            const resolved = window.navigationApi.getLastSpeechResolved?.();
            const destinationLabel = resolved?.label || query;
            statusMsg.textContent = `Route started from ${locationValue.textContent || 'your current location'} to ${destinationLabel}.`;

            startObstacleDetection();
            startDetectionBtn.disabled = true;
            stopDetectionBtn.disabled = false;

            speak(`Starting navigation to ${destinationLabel}.`, true);
        }, 700);
    }

    function startDestinationRecognition() {
        if (destinationListening || destinationFlowFinished) return;

        const Recognition = getSpeechRecognitionConstructor();
        if (!Recognition) {
            speak('Voice destination input is not supported in this browser. Please use Chrome or Edge.', true);
            return;
        }

        stopDestinationPromptLoop();
        window.feedbackAudio.reset();
        destinationListening = true;
        destinationMicBtn.classList.add('listening');
        destinationSpeechStatus.textContent = 'Listening for your destination...';

        const recognition = new Recognition();
        destinationRecognition = recognition;
        recognition.lang = 'en-IN';
        recognition.continuous = false;
        recognition.interimResults = false;
        recognition.maxAlternatives = 5;

        recognition.onstart = () => {
            destinationListening = true;
            destinationMicBtn.classList.add('listening');
        };

        recognition.onresult = (event) => {
            const result = event.results?.[0];
            const transcripts = [];
            for (let i = 0; result && i < result.length; i++) {
                const text = result[i]?.transcript?.trim();
                if (text) transcripts.push(text);
            }
            if (transcripts.length) finishDestinationFlow(transcripts[0], transcripts.slice(1));
        };

        recognition.onerror = (event) => {
            console.error('Destination speech recognition error:', event.error);
            destinationListening = false;
            destinationMicBtn.classList.remove('listening');

            if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
                speak('Microphone permission is required. Please allow microphone access and press the mic again.', true, () => {
                    if (!destinationFlowFinished) startDestinationPromptLoop();
                });
            } else {
                speak('I could not hear the destination. Please press the microphone and try again.', true, () => {
                    if (!destinationFlowFinished) startDestinationPromptLoop();
                });
            }
        };

        recognition.onend = () => {
            destinationListening = false;
            destinationMicBtn.classList.remove('listening');
            if (!destinationFlowFinished && !destinationSpeechStatus.textContent.startsWith('Destination heard:')) {
                speak('Please press the microphone and tell your destination.', true, () => {
                    if (!destinationFlowFinished) startDestinationPromptLoop();
                });
            }
        };

        try {
            recognition.start();
        } catch (err) {
            console.error('Could not start speech recognition:', err);
            destinationListening = false;
            destinationMicBtn.classList.remove('listening');
            speak('Please press the microphone again to tell your destination.', true, () => {
                if (!destinationFlowFinished) startDestinationPromptLoop();
            });
        }
    }

    async function initializeApp() {
        if (initializationStarted) return;
        initializationStarted = true;
        overlay.style.display = 'none';
        localizationScreen.classList.remove('hidden');

        if (navigator.vibrate) navigator.vibrate([200, 100, 200]);

        localizationMessage.textContent = 'Please wait while we are getting your location';
        localizationSubMessage.textContent = 'Starting camera, natural landmark and AprilTag detection...';

        // Prevent manual obstacle detection from being started before localization.
        startDetectionBtn.disabled = true;
        stopDetectionBtn.disabled = true;

        // Speak immediately while this function is still running from the user's tap.
        speak('Please wait while we are getting your location.', true);

        try {
            // The first getUserMedia call is intentionally inside the user's tap handler.
            // This unlocks camera permission and browser speech on mobile browsers.
            await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
            await startCameraForLocalization();

            // Some browsers delay speech while the camera permission dialog is
            // being handled. Retry once after the camera is ready.
            if (!isSpeakingNow) {
                speak('Please wait while we are getting your location.', true);
            }

            // Do NOT start obstacle detection here. It must wait until
            // AprilTag localization confirms the current location.

            window.localizationApi.startLocalizationLoop(
                localizationVideo,
                localizationCanvas,
                {
                    onStart: () => {
                        localizationState.textContent = 'SCANNING LANDMARKS';
                    },
                    onResult: (data) => {
                        updateLocalizationUI(data);

                        if (data.status === 'VISIBLE' && data.hybrid?.current_area && !data.hybrid.area_is_last_known) {
                            if (lastCandidateTag === data.best_tag_id) candidateCount += 1;
                            else {
                                lastCandidateTag = data.best_tag_id;
                                candidateCount = 1;
                            }

                            localizationMessage.textContent = 'AprilTag detected. Confirming location...';
                            localizationSubMessage.textContent = `Tag ${data.best_tag_id} visible • landmark and tag localization`;

                            // Require two consecutive detections for a stable initial lock.
                            if (candidateCount >= 2) {
                                showNavigationInterface(data.location_text);
                            }
                        } else {
                            lastCandidateTag = null;
                            candidateCount = 0;
                            localizationMessage.textContent = 'Please wait while we are getting your location';
                            localizationSubMessage.textContent = 'Scanning natural landmarks and mapped AprilTags...';
                        }
                    },
                    onError: () => {
                        localizationState.textContent = 'Localization Error';
                        localizationSubMessage.textContent = 'Camera/localization request failed. Retrying...';
                    },
                    onStop: () => {
                        localizationState.textContent = 'Stopped';
                    },
                }
            );


        } catch (err) {
            console.error('Initialization failed:', err);
            localizationMessage.textContent = 'Camera permission is required';
            localizationSubMessage.textContent = 'Please allow camera access and tap the start screen again.';
            speak('Camera permission is required to locate you.', true);
        }
    }

    overlay.addEventListener('click', initializeApp, { once: true });
    overlay.addEventListener('touchstart', initializeApp, { once: true });

    destinationMicBtn.addEventListener('click', startDestinationRecognition);

    refreshCamerasBtn.addEventListener('click', async () => {
        await window.obstacleApi.listCameras(cameraSelect);
        await window.obstacleApi.startCamera(video, cameraSelect);
        localizationVideo.srcObject = window.obstacleApi.stream;
    });

    cameraSelect.addEventListener('change', async () => {
        window.obstacleApi.selectedDeviceId = cameraSelect.value;
        await window.obstacleApi.startCamera(video, cameraSelect);
        localizationVideo.srcObject = window.obstacleApi.stream;
    });

    // Manual controls are retained for testing, but the normal workflow starts automatically.
    startDetectionBtn.addEventListener('click', () => {
        window.obstacleApi.startDetectionLoop(video, canvas, {
            onStart: () => { systemState.textContent = 'Live Detection Running'; },
            onDetecting: () => { systemState.textContent = 'Detecting'; },
            onResult: updateDetectionUI,
            onStale: markDetectionStale,
            onError: () => { systemState.textContent = 'Detection Error'; },
            onStop: () => { systemState.textContent = 'Detection Stopped'; },
        }, { startBtn: startDetectionBtn, stopBtn: stopDetectionBtn });
    });

    stopDetectionBtn.addEventListener('click', () => {
        window.obstacleApi.stopDetectionLoop(
            { onStop: () => { systemState.textContent = 'Detection Stopped'; } },
            { startBtn: startDetectionBtn, stopBtn: stopDetectionBtn }
        );
        window.localizationApi.stopLocalizationLoop({ onStop: () => { localizationState.textContent = 'Stopped'; } });
    });
    // Additive bridge: reuse the existing location/voice screen transition.
    // No existing function body or detection callback is changed.
    window.naturalLandmarkAppBridge = {
        confirmArea: showNavigationInterface,
        renderAprilTag: updateLocalizationUI,
    };
})();
