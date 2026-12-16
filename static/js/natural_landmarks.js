// Optional natural-landmark extension. Original detection and voice functions
// stay intact; only their public APIs and the two explicit bridges are used.
(function () {
    'use strict';
    const el = id => document.getElementById(id);
    if (!el('naturalLandmarkCard') || !window.localizationApi || !window.navigationApi) return;

    const state = { enabled: true, busy: false, epoch: 0, lastData: null,
        lastSpeech: '', lastError: '', timer: null, routeActive: false,
        speechKey: '', speechAt: 0, speechPaused: false };
    const capture = document.createElement('canvas');
    const original = {
        start: window.localizationApi.startLocalizationLoop,
        buildSpeech: window.navigationApi.buildRouteFromSpeech,
        build: window.navigationApi.buildRoute,
        clear: window.navigationApi.clearRoute,
        error: window.navigationApi.getLastSpeechError,
        errorType: window.navigationApi.getLastSpeechErrorType,
    };
    const text = (id, value) => { if (el(id)) el(id).textContent = value ?? '--'; };

    function resetRouteSpeech() {
        state.epoch += 1;
        state.lastSpeech = '';
        state.speechKey = '';
        state.speechAt = 0;
        state.routeActive = false;
        window.feedbackAudio.cancelSource('natural-navigation');
    }

    function queueRouteSpeech(nav, fromFrame) {
        const key = JSON.stringify([nav.destination?.type, nav.destination?.id,
            nav.current_area, nav.route, nav.type, nav.instruction]);
        if (state.speechKey !== key) {
            window.feedbackAudio.cancelSource('natural-navigation');
            state.speechKey = key;
            state.lastSpeech = '';
        }
        if (fromFrame) state.speechAt = performance.now();
        const navigating = window.obstacleApi?.isDetecting &&
            !el('appShell').classList.contains('hidden');
        if (!fromFrame || !navigating || state.speechPaused || !nav.active ||
                !nav.instruction || state.lastSpeech === key) return;
        window.feedbackAudio.say(nav.instruction, {
            source: 'natural-navigation', priority: 2, ttl: 2500, force: true,
            isValid: () => !state.speechPaused && state.routeActive &&
                state.speechKey === key && window.obstacleApi.isDetecting &&
                performance.now() - state.speechAt < 2500,
            onEnd: completed => {
                if (completed && state.speechKey === key) state.lastSpeech = key;
            },
        });
    }

    function applyConfiguration(data) {
        state.enabled = true;
        text('naturalReferences', data.reference_count || 0);
        text('naturalSetupStatus', (data.warnings || []).join(' ') || 'Natural landmark area navigation is enabled.');
        const select = el('naturalDestination');
        select.replaceChildren();
        for (const [id, area] of Object.entries(data.areas || {})) {
            const option = document.createElement('option');
            option.value = `area:${id}`;
            option.textContent = `${area.label || id} (area)`;
            select.appendChild(option);
        }
        for (const [id, tag] of Object.entries(data.tags || {})) {
            const option = document.createElement('option');
            option.value = `tag:${id}`;
            option.textContent = `${tag.location || `Tag ${id}`} (AprilTag${tag.area ? '' : ' — area not configured'})`;
            option.disabled = !tag.area;
            select.appendChild(option);
        }
    }

    function drawOverlay(data) {
        text('routeDistance', 'Landmark guidance');
        text('headingValue', data.hybrid?.floor == null ? 'Floor not configured' : `Floor ${data.hybrid.floor}`);
    }

    function render(data, fromFrame = false) {
        state.lastData = data;
        const natural = data.natural || {};
        const hybrid = data.hybrid || {};
        const nav = data.natural_navigation || {};
        state.routeActive = Boolean(nav.active);
        queueRouteSpeech(nav, fromFrame);
        if (natural.reference_count != null) state.enabled = true;
        text('naturalReferences', natural.reference_count || 0);
        text('naturalRecognition', natural.error || natural.status || 'Waiting');
        text('naturalArea', hybrid.area_label ? `${hybrid.area_label}${hybrid.area_is_last_known ? ' (last confirmed)' : ''}` : 'Unknown');
        text('naturalMatches', `${natural.matches || 0} / ${natural.inliers || 0}`);
        text('naturalRoute', (nav.route || []).join(' → '));
        if (natural.status === 'ERROR' && !hybrid.current_area) {
            text('naturalInstruction', 'Landmark recognition unavailable; retrying.');
            return;
        }
        if (nav.instruction) text('naturalInstruction', nav.instruction);
        state.routeActive = Boolean(nav.active);
        if (hybrid.area_label) text('currentLocationBanner', hybrid.area_label);
        if (fromFrame && hybrid.current_area && !hybrid.area_is_last_known) {
            // The original function handles its own one-time guard and speech flow.
            window.naturalLandmarkAppBridge?.confirmArea(hybrid.area_label);
        }
        if (state.enabled && nav.active) {
            text('navigationInstruction', nav.instruction);
            text('routeStatus', nav.arrived ? nav.instruction : `Area navigation to ${nav.destination.label}`);
            drawOverlay(data);
        }
    }

    async function loadConfiguration() {
        const res = await fetch('/natural/status');
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.error || 'Could not load landmark configuration.');
        applyConfiguration(data);
        render(data);
    }
    const ready = loadConfiguration().catch(err => text('naturalSetupStatus', err.message));

    // Decorate the public loop entry point, preserving the original callback.
    // /localize adds natural fields without replacing any AprilTag field.
    window.localizationApi.startLocalizationLoop = function (video, canvas, callbacks) {
        return original.start.call(this, video, canvas, {
            ...callbacks,
            onResult(data) {
                callbacks.onResult(data);
                render(data, true);
                if (state.enabled && !el('localizationScreen').classList.contains('hidden')) {
                    text('localizationSubMessage', data.natural?.raw_landmark
                        ? `Confirming natural landmark ${data.natural.raw_landmark}...`
                        : 'Scanning natural landmarks and mapped AprilTags.');
                }
            },
        });
    };

    async function buildNatural(destination) {
        resetRouteSpeech();
        state.speechPaused = true;
        state.lastError = '';
        try {
            const res = await fetch('/natural/destination', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(destination),
            });
            const data = await res.json();
            if (!res.ok || !data.success) throw new Error(data.error || 'Could not start area navigation.');
            state.lastSpeech = '';
            render(data);
            return true;
        } catch (err) {
            state.lastError = err.message;
            text('naturalInstruction', err.message);
            text('routeStatus', err.message);
            return false;
        } finally {
            state.epoch += 1;
            state.speechPaused = false;
        }
    }

    // Reuse the teammates' exact/ambiguous voice matching unchanged. Only route
    // creation is delegated to the area service when reference photos exist.
    window.navigationApi.buildRouteFromSpeech = async function (query, alternatives = []) {
        await ready;
        state.lastError = '';
        if (!state.enabled) return original.buildSpeech(query, alternatives);
        const node = await window.navigationApi.setDestinationFromSpeech(query, alternatives);
        if (!node) return false;
        return buildNatural({ type: 'node', id: node.id });
    };
    window.navigationApi.getLastSpeechError = () => state.lastError || original.error();
    window.navigationApi.getLastSpeechErrorType = () => state.lastError ? 'route' : original.errorType();
    window.navigationApi.buildRoute = async function () {
        await ready;
        if (!state.enabled) return original.build();
        const node = window.naturalLandmarkNavigationBridge?.getSelectedDestination();
        if (!node) {
            text('routeStatus', 'Select a destination from the search results.');
            return false;
        }
        return buildNatural({ type: 'node', id: node.id });
    };
    window.naturalNavigationController = { build: () => window.navigationApi.buildRoute() };
    el('buildRouteBtn').addEventListener('click', event => {
        if (!state.enabled) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        window.navigationApi.buildRoute();
    }, true);

    async function clearNatural() {
        resetRouteSpeech();
        state.speechPaused = true;
        state.lastSpeech = '';
        state.lastError = '';
        try {
            const res = await fetch('/natural/destination', { method: 'DELETE' });
            const data = await res.json();
            if (res.ok) render(data);
        } catch (err) { text('naturalInstruction', err.message); }
        finally { state.epoch += 1; state.speechPaused = false; }
    }
    window.navigationApi.clearRoute = function () { original.clear(); return clearNatural(); };
    el('clearRouteBtn').addEventListener('click', clearNatural);
    el('naturalRouteBtn').addEventListener('click', async () => {
        const value = el('naturalDestination').value;
        if (!value) return;
        if (!state.enabled) { text('naturalInstruction', 'Add landmark reference photos first.'); return; }
        const [type, id] = value.split(':');
        await buildNatural({ type, id });
    });
    el('naturalReloadBtn').addEventListener('click', async () => {
        resetRouteSpeech();
        state.speechPaused = true;
        try {
            const res = await fetch('/natural/reload', { method: 'POST' });
            const data = await res.json();
            if (!res.ok || !data.success) throw new Error(data.error || 'Reload failed.');
            original.clear();
            state.lastSpeech = '';
            await loadConfiguration();
        } catch (err) { text('naturalSetupStatus', err.message); }
        finally { state.epoch += 1; state.speechPaused = false; }
    });

    // Resume localization during navigation, using the SAME camera stream and
    // unchanged /localize service. Do not acquire another camera or touch /detect.
    async function tick() {
        try {
            const video = el('video');
            if (!state.enabled || state.busy || !window.obstacleApi?.isDetecting ||
                window.localizationApi.isRunning || !video.videoWidth || !video.videoHeight) return;
            state.busy = true;
            const epoch = state.epoch, stream = video.srcObject;
            capture.width = 640;
            capture.height = Math.round(video.videoHeight * 640 / video.videoWidth);
            capture.getContext('2d').drawImage(video, 0, 0, capture.width, capture.height);
            const blob = await new Promise(resolve => capture.toBlob(resolve, 'image/jpeg', .8));
            if (!blob) return;
            const form = new FormData();
            form.append('frame', blob, 'frame.jpg');
            const res = await fetch('/localize', { method: 'POST', body: form });
            const data = await res.json();
            if (epoch !== state.epoch || stream !== video.srcObject || !window.obstacleApi.isDetecting) return;
            if (!res.ok) throw new Error(data.error || 'Localization request failed.');
            window.naturalLandmarkAppBridge?.renderAprilTag(data);
            render(data, true);
        } catch (err) {
            text('naturalRecognition', err.message);
        } finally {
            state.busy = false;
            state.timer = setTimeout(tick, 700);
        }
    }
    for (const [id, event] of [['stopDetectionBtn', 'click'], ['cameraSelect', 'change'], ['refreshCamerasBtn', 'click']]) {
        el(id).addEventListener(event, resetRouteSpeech);
    }
    state.timer = setTimeout(tick, 700);
})();
