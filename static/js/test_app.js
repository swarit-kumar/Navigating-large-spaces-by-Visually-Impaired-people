(function () {
    'use strict';
    const $ = id => document.getElementById(id);
    const audio = window.feedbackAudio, camera = window.obstacleApi;
    const video = $('video');
    const settings = JSON.parse($('detectionSettings').textContent);
    camera.maxFps = settings.maxFps; camera.maxFrameAgeMs = settings.maxFrameAgeMs;
    let saved = null, running = false, navigating = false, busy = false, listening = false;
    let generation = 0, streamId = '', frameTimer = null, framePromise = null;
    let lastFrame = null, frameAt = 0, nav = null, navKey = '', delivered = '', navAt = 0;
    let recognition = null;
    let deliveredAt = 0, statusKey = '', statusAt = 0, statusDelivered = '';
    const headings = [[0, 'Initial forward (0°)'], [90, 'Right of initial forward (90°)'],
        [180, 'Opposite initial forward (180°)'], [270, 'Left of initial forward (270°)']];
    const navigationFrameAgeMs = 4000;
    const graph = () => saved?.graph || {nodes: {}, edges: [], tags: {}, views: {}};
    const label = id => graph().nodes[id]?.label || id || 'Unknown';
    const notice = (text, error = false) => { $('message').textContent = text; $('message').classList.toggle('error', error); };

    async function api(url, options = {}) {
        const response = await fetch(url, options);
        let data;
        try { data = await response.json(); } catch (_) { throw new Error(`Request failed (${response.status}). Check the app terminal.`); }
        if (!response.ok || data.success === false || data.error) throw new Error(data.error || `Request failed (${response.status}).`);
        return data;
    }
    const post = (url, body) => api(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    function option(value, title) { const o = document.createElement('option'); o.value = value; o.textContent = title; return o; }
    function fill(id, items, prefix = []) {
        const select = $(id), old = select.value;
        select.replaceChildren(...[...prefix, ...items].map(([value, title]) => option(value, title)));
        if ([...select.options].some(o => o.value === old)) select.value = old;
    }
    function button(title, action, cls = 'secondary') {
        const b = document.createElement('button'); b.type = 'button'; b.textContent = title; b.className = cls;
        b.addEventListener('click', () => run(action)); return b;
    }
    function controls() {
        const rec = saved?.graph.recording;
        $('recordStartBtn').disabled = busy || Boolean(rec);
        $('recordFinishBtn').disabled = busy || !rec;
        $('recordUndoBtn').disabled = busy || !rec?.steps.length;
        $('recordSaveBtn').disabled = busy || !rec;
        $('recordTurn').disabled = !rec?.steps.length;
        $('cameraStartBtn').disabled = busy || running;
        $('cameraStopBtn').disabled = busy || !running;
        $('navigateBtn').disabled = busy || !Object.keys(graph().nodes).length;
        $('stopNavBtn').disabled = busy || !navigating;
    }
    async function run(action) {
        if (busy) return;
        busy = true; controls();
        try { await action(); } catch (error) { notice(error.message || String(error), true); }
        finally { busy = false; controls(); }
    }
    function bind(id, action, event = 'click') {
        $(id).addEventListener(event, e => { e.preventDefault(); run(action); });
    }
    function bearing(a, b) {
        const e = graph().edges.find(x => (x.a === a && x.b === b) || (x.a === b && x.b === a));
        return e ? e.a === a ? e.bearing : (e.bearing + 180) % 360 : null;
    }
    function facingItems(node) {
        return graph().edges.filter(e => e.a === node || e.b === node).map(e => {
            const other = e.a === node ? e.b : e.a;
            return [bearing(node, other), `Toward ${label(other)}`];
        });
    }
    function resetSpeech() {
        navKey = ''; delivered = ''; navAt = 0;
        deliveredAt = 0; statusKey = ''; statusDelivered = '';
        audio.cancelSource('natural-navigation');
        audio.cancelSource('navigation-status');
    }
    async function stopNavigation() {
        navigating = false; nav = null; resetSpeech();
        $('navigationInstruction').textContent = 'No active route.'; $('routeText').textContent = '';
        await api('/natural/destination', {method: 'DELETE'});
        $('navStatus').textContent = 'Navigation stopped. Camera can remain on for recording.';
    }
    async function edit(action, fields = {}, photo = null) {
        if (!saved) throw new Error('Wait for saved data to load.');
        await stopNavigation();
        const payload = {action, layout_id: saved.layout_id, revision: saved.revision, ...fields};
        const form = new FormData(); form.append('payload', JSON.stringify(payload));
        if (photo) form.append('photo', photo, 'landmark.jpg');
        const before = new Set(Object.keys(graph().nodes));
        try { saved = await api('/data/edit', {method: 'POST', body: form}); }
        catch (err) { saved = await api('/data'); render(); throw err; }
        lastFrame = null; frameAt = 0; render();
        if (action === 'add_node') { $('editNode').value = Object.keys(graph().nodes).find(id => !before.has(id)) || ''; renderEditor(); }
        notice('Saved. Changes are stored automatically.');
    }
    function render() {
        const g = graph(), nodes = Object.entries(g.nodes).map(([k, n]) => [k, n.label]);
        const selectedDestination = $('destinationSelect').value;
        fill('layoutSelect', saved.layouts.map(x => [x.id, x.name])); $('layoutSelect').value = saved.layout_id;
        fill('recordExisting', nodes, [['', 'Create new checkpoint']]);
        fill('editNode', nodes, [['', 'Create new checkpoint']]);
        ['edgeFrom', 'edgeTo', 'previewStart'].forEach(id => fill(id, nodes));
        fill('destinationSelect', nodes.filter(([id]) => g.nodes[id].destination), [['', 'Choose a destination']]);
        // Every tag is also selectable, including tags at checkpoints not marked as destinations.
        for (const [id, tag] of Object.entries(g.tags)) $('destinationSelect').append(option(`tag:${id}`, `AprilTag ${id} — ${label(tag.node)}`));
        if ([...$('destinationSelect').options].some(o => o.value === selectedDestination)) $('destinationSelect').value = selectedDestination;
        const connections = g.edges.flatMap(e => [[e.bearing, `${label(e.a)} → ${label(e.b)}`], [(e.bearing + 180) % 360, `${label(e.b)} → ${label(e.a)}`]]);
        fill('recordHeading', connections, headings);
        fill('edgeHeading', connections, headings);
        fill('previewHeading', headings, [['', 'Assume forward along first connection']]);
        $('dataSummary').textContent = `${nodes.length} checkpoints · ${g.edges.length} bidirectional connections · ${Object.keys(g.tags).length} AprilTags · ${Object.keys(g.views).length} landmark photos · saved on this laptop`;
        $('dataWarnings').textContent = saved.warnings.join(' ');
        $('nodeTable').replaceChildren();
        for (const [id, n] of Object.entries(g.nodes)) {
            const row = document.createElement('tr');
            const fields = [n.label, n.kind, Object.entries(g.tags).filter(([, t]) => t.node === id).map(([k]) => k).join(', ') || '—',
                Object.values(g.views).filter(v => v.node === id).length,
                g.edges.filter(e => e.a === id || e.b === id).map(e => label(e.a === id ? e.b : e.a)).join(', ') || '—', n.destination ? 'Yes' : 'No'];
            fields.forEach((value, index) => {
                const cell = document.createElement('td');
                if (!index) cell.append(button(value, () => { $('editNode').value = id; renderEditor(); }));
                else cell.textContent = value;
                row.append(cell);
            });
            $('nodeTable').append(row);
        }
        $('edgeList').replaceChildren();
        g.edges.forEach(e => {
            const li = document.createElement('li'); li.textContent = `${label(e.a)} ↔ ${label(e.b)} · direction ${e.bearing}° / ${(e.bearing + 180) % 360}° · cost ${e.distance}`;
            li.append(button('Edit', () => { $('edgeFrom').value = e.a; $('edgeTo').value = e.b; $('edgeHeading').value = String(e.bearing); $('edgeDistance').value = e.distance; }));
            li.append(button('Delete', async () => { if (confirm('Delete this connection in both directions?')) await edit('disconnect', {a: e.a, b: e.b}); }, 'danger'));
            $('edgeList').append(li);
        });
        const rec = g.recording;
        $('recordStatus').textContent = rec ? `${rec.name}: ${rec.steps.length} checkpoints saved. ${rec.steps.length ? 'Last: ' + label(rec.steps.at(-1).node) : 'Save the starting checkpoint.'} You can close and resume this recording.` : 'No active recording. Start one or edit saved data directly.';
        $('recordSteps').replaceChildren();
        (rec?.steps || []).forEach(s => { const li = document.createElement('li'); li.textContent = label(s.node); $('recordSteps').append(li); });
        renderEditor(); controls();
    }
    function renderEditor() {
        const id = $('editNode').value, n = graph().nodes[id];
        $('editLabel').value = n?.label || ''; $('editKind').value = n?.kind || 'area';
        $('editTags').value = Object.entries(graph().tags).filter(([, t]) => t.node === id).map(([k]) => k).join(', ');
        $('editAliases').value = n?.aliases.join(', ') || ''; $('editDestination').checked = n?.destination ?? true;
        $('deleteNodeBtn').disabled = !n;
        fill('viewHeading', facingItems(id), headings);
        $('viewList').replaceChildren();
        for (const [key, view] of Object.entries(graph().views).filter(([, v]) => v.node === id)) {
            const card = document.createElement('div'); card.className = 'photo-card';
            const img = document.createElement('img'); img.src = `/data/photo/${key}?r=${saved.revision}`; img.alt = view.label;
            const title = document.createElement('input'); title.value = view.label; title.setAttribute('aria-label', 'Landmark view name');
            const direction = document.createElement('select'); direction.setAttribute('aria-label', 'Landmark view facing direction');
            [...headings, ...facingItems(id), [view.heading, `Saved direction ${view.heading}°`]].forEach(([v, t]) => direction.append(option(v, t)));
            direction.value = String(view.heading);
            card.append(img, title, direction,
                button('Save view changes', () => edit('edit_view', {id: key, label: title.value, heading: Number(direction.value)})),
                button('Delete photo', async () => { if (confirm('Delete this landmark view?')) await edit('delete_view', {id: key}); }, 'danger'));
            $('viewList').append(card);
        }
    }
    async function snapshot(canvas = $('photoCanvas')) {
        if (!running || !video.videoWidth || !video.videoHeight) throw new Error('Start the camera and wait for its preview, or upload a photo.');
        const scale = Math.min(640 / video.videoWidth, 1140 / video.videoHeight);
        canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
        canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
        canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.9));
        if (!blob) throw new Error('Could not capture the webcam image.');
        return blob;
    }
    function queueNavigation(force = false) {
        if (!navigating || !running || listening || !nav?.active) return;
        const key = JSON.stringify([nav.destination, nav.current_area, nav.route, nav.type, nav.instruction]);
        if (key !== navKey) { navKey = key; delivered = ''; }
        if (force) { delivered = ''; }
        const movement = nav.type === 'GUIDANCE';
        if (delivered === key && (!movement || performance.now() - deliveredAt < 12000)) return;
        audio.say(nav.instruction, {source: 'natural-navigation', movement, ttl: 2500, force: true,
            isValid: () => navigating && running && !listening && navKey === key && performance.now() - navAt < navigationFrameAgeMs,
            onEnd: ok => { if (ok && navKey === key) { delivered = key; deliveredAt = performance.now(); } }});
    }
    function speakStatus(key, text, force = false) {
        if (key !== statusKey) { statusKey = key; statusDelivered = ''; }
        if (!force && statusDelivered === key && performance.now() - statusAt < 12000) return;
        audio.say(text, {source: 'navigation-status', movement: false, ttl: 15000, force: true,
            isValid: () => statusKey === key && !listening,
            onEnd: ok => { if (ok && statusKey === key) { statusDelivered = key; statusAt = performance.now(); } }});
    }
    function renderLocation(data) {
        lastFrame = data; frameAt = performance.now();
        if (statusKey === 'stale-location') { statusKey = ''; statusDelivered = ''; }
        const h = data.hybrid || {}, n = data.natural || {};
        $('tagValue').textContent = data.status === 'VISIBLE' ? `${data.best_tag_id} · ${data.range_m ?? '?'} m` : data.status;
        $('landmarkValue').textContent = `${n.status || 'Waiting'}${n.stable_landmark ? ' · ' + (graph().views[n.stable_landmark]?.label || '') : ''} · ${n.matches || 0} matches / ${n.inliers || 0} inliers${n.hint ? ' · ' + n.hint : ''}`;
        $('locationValue').textContent = h.current_area ? `${h.area_label}${h.area_is_last_known ? ' (last known)' : ''}` : 'Not located';
        $('sourceValue').textContent = h.area_source || 'Scanning';
        if (navigating) {
            nav = data.natural_navigation; navAt = performance.now();
            $('navigationInstruction').textContent = nav.instruction;
            const skipped = nav.skipped_checkpoints || [];
            const remaining = nav.route.map(label).join(' → ');
            $('routeText').textContent = skipped.length
                ? `Resumed at ${label(nav.current_area)} · missed ${skipped.map(label).join(', ')}. ${remaining}`
                : remaining;
            $('navStatus').textContent = nav.type === 'ARRIVED' ? 'Destination confirmed.' : `Live navigation · ${nav.type.toLowerCase().replaceAll('_', ' ')}`;
            $('headingValue').textContent = nav.heading_source || 'Assumed forward at start';
            queueNavigation();
        }
    }
    async function localizeTick(mine) {
        if (!running || mine !== generation) return;
        if (!framePromise && !busy && video.videoWidth && video.videoHeight) {
            const captured = performance.now();
            framePromise = (async () => {
                const blob = await snapshot($('localizationCanvas'));
                if (!running || mine !== generation) return;
                const form = new FormData(); form.append('frame', blob, 'frame.jpg'); form.append('stream_id', streamId);
                const controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), 12000);
                try {
                    const data = await api('/localize', {method: 'POST', body: form, signal: controller.signal});
                    if (!running || mine !== generation) return;
                    if (data.data_version && (data.data_version.layout_id !== saved.layout_id || data.data_version.revision !== saved.revision)) {
                        navigating = false; resetSpeech(); saved = await api('/data'); render();
                        notice('Saved data changed. Choose your destination again.'); return;
                    }
                    if (performance.now() - captured > navigationFrameAgeMs) throw new Error('Localisation is slow; waiting for a fresh frame.');
                    renderLocation(data);
                } finally { clearTimeout(timeout); }
            })();
            try { await framePromise; }
            catch (err) { if (running && mine === generation) { resetSpeech(); $('sourceValue').textContent = err.message; } }
            finally { framePromise = null; }
        }
        if (running && mine === generation) frameTimer = setTimeout(() => localizeTick(mine), 220);
    }
    function startDetection() {
        audio.setDetectionEnabled($('obstacleEnabled').checked);
        if (!$('obstacleEnabled').checked) { $('detectionValue').textContent = 'Off — localisation test'; $('wallValue').textContent = 'Off'; return; }
        camera.startDetectionLoop(video, $('captureCanvas'), {
            onStart: () => { $('detectionValue').textContent = 'Starting'; }, onDetecting: () => {},
            onResult: data => {
                audio.updateDetection(data);
                $('detectionValue').textContent = data.speech_text || data.best_obstacle?.type || 'No obstacle alert';
                $('wallValue').textContent = data.wall?.feedback_state || data.wall?.status || 'Waiting';
                $('metrics').textContent = `${(data.client_metrics?.processed_fps || 0).toFixed(1)} FPS · ${Math.round(data.client_metrics?.frame_age_ms || 0)} ms frame age · ${data.person_count || 0} people`;
                camera.renderObjects($('objectsList'), data.all_objects || []);
                const preview = data.wall?.preview_data_url;
                if (preview) { $('wallPreview').src = preview; $('wallPreview').classList.remove('hidden'); }
            },
            onStale: () => { $('detectionValue').textContent = 'Waiting for fresh detection'; },
            onError: err => { $('detectionValue').textContent = err.message; }, onStop: () => {},
        }, {startBtn: {disabled: false}, stopBtn: {disabled: false}});
    }
    function stopDetection() {
        camera.stopDetectionLoop({onStop: () => {}}, {startBtn: {disabled: false}, stopBtn: {disabled: false}});
    }
    async function startCamera() {
        if (running) return;
        if (!navigator.mediaDevices?.getUserMedia) throw new Error('Open the app over HTTPS on your phone, or via http://localhost:5000 on the computer running it.');
        await camera.listCameras($('cameraSelect'));
        try { await camera.startCamera(video, $('cameraSelect')); }
        catch (_) { throw new Error('Could not open the webcam. Allow camera access and close other apps using it, then retry.'); }
        running = true; const mine = ++generation; streamId = `${Date.now()}-${mine}`;
        try { await post('/natural/reset', {stream_id: streamId}); }
        catch (err) { running = false; camera.stream?.getTracks().forEach(t => t.stop()); camera.stream = null; video.srcObject = null; throw err; }
        await camera.listCameras($('cameraSelect'));
        $('cameraStatus').textContent = 'Running';
        startDetection(); localizeTick(mine); controls();
    }
    async function stopCamera() {
        running = false; ++generation; clearTimeout(frameTimer);
        recognition?.abort(); listening = false;
        stopDetection();
        camera.stream?.getTracks().forEach(t => t.stop()); camera.stream = null; video.srcObject = null;
        lastFrame = null; frameAt = 0; $('cameraStatus').textContent = 'Stopped'; $('locationValue').textContent = 'Not located';
        await stopNavigation();
        controls();
    }
    document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => {
        document.querySelectorAll('[data-tab]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
        document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('hidden', p.id !== b.dataset.tab));
    }));
    bind('newLayoutBtn', async () => { await edit('new_layout', {name: $('layoutName').value}); $('layoutName').value = ''; });
    bind('renameLayoutBtn', () => edit('rename_layout', {name: $('layoutName').value || saved.name}));
    bind('layoutSelect', () => edit('select_layout', {id: $('layoutSelect').value}), 'change');
    bind('recordStartBtn', () => edit('start_recording', {name: $('recordName').value, heading: Number($('recordHeading').value)}));
    bind('recordFinishBtn', () => edit('finish_recording'));
    bind('recordUndoBtn', () => edit('undo_step'));
    bind('useTagBtn', () => {
        if (!lastFrame || lastFrame.status !== 'VISIBLE' || performance.now() - frameAt > 2000) throw new Error('Point the webcam at an AprilTag and wait until its ID appears.');
        $('pointTags').value = String(lastFrame.best_tag_id);
    });
    bind('checkpointForm', async () => {
        const photo = $('pointPhoto').checked ? await snapshot() : null;
        await edit('record_step', {label: $('pointName').value, existing: $('recordExisting').value,
            kind: $('pointKind').value, destination: $('pointDestination').checked,
            tags: $('pointTags').value, turn: $('recordTurn').value}, photo);
        $('pointName').value = ''; $('pointTags').value = ''; $('recordTurn').value = 'forward'; $('recordExisting').value = '';
        notice('Checkpoint saved. Walk to the next checkpoint, then select the turn you took when leaving this one.');
    }, 'submit');
    $('editNode').addEventListener('change', renderEditor);
    bind('nodeForm', async () => {
        const id = $('editNode').value;
        await edit(id ? 'edit_node' : 'add_node', {id, label: $('editLabel').value, kind: $('editKind').value,
            tags: $('editTags').value, destination: $('editDestination').checked, aliases: $('editAliases').value});
    }, 'submit');
    bind('deleteNodeBtn', async () => { if (confirm('Delete this checkpoint, its photos, tags and connections?')) await edit('delete_node', {id: $('editNode').value}); });
    bind('viewForm', async () => {
        if (!$('editNode').value) throw new Error('Select a saved checkpoint first.');
        const photo = $('viewFile').files[0] || await snapshot();
        await edit('add_view', {id: $('editNode').value, heading: Number($('viewHeading').value), view_label: $('viewName').value}, photo);
        $('viewFile').value = ''; $('viewName').value = '';
    }, 'submit');
    bind('edgeForm', () => edit('connect', {a: $('edgeFrom').value, b: $('edgeTo').value,
        heading: Number($('edgeHeading').value), distance: $('edgeDistance').value}), 'submit');
    bind('importFile', async () => {
        const file = $('importFile').files[0]; if (!file) return;
        await stopNavigation(); const body = new FormData(); body.append('backup', file);
        saved = await api('/data/import', {method: 'POST', body}); render(); $('importFile').value = '';
        notice('Imported as a new layout. Existing layouts were retained.');
    }, 'change');
    bind('cameraStartBtn', startCamera);
    bind('cameraStopBtn', stopCamera);
    bind('refreshCamerasBtn', () => camera.listCameras($('cameraSelect')));
    bind('cameraSelect', async () => { camera.selectedDeviceId = $('cameraSelect').value || null; if (running) { await stopCamera(); await startCamera(); } }, 'change');
    bind('obstacleEnabled', async () => { resetSpeech(); stopDetection(); if (running) startDetection(); }, 'change');
    $('detectionMaxFps').addEventListener('change', () => { camera.maxFps = Math.max(1, Math.min(15, Number($('detectionMaxFps').value) || 5)); });
    // Shared by the Start navigation button and the voice start screen.
    async function beginNavigation(choice) {
        if (!choice) throw new Error('Add or select a destination first.');
        if (graph().recording) throw new Error('Finish the active recording before starting navigation.');
        navigating = false; resetSpeech();
        speakStatus('starting', 'Starting navigation. Finding your location.');
        await startCamera();
        const selected = choice.startsWith('tag:') ? {type: 'tag', id: choice.slice(4)} : {type: 'node', id: choice};
        const result = await post('/natural/destination', selected);
        navigating = true; nav = result.natural_navigation;
        $('navigationInstruction').textContent = nav.instruction;
        $('navStatus').textContent = Object.keys(graph().tags).length ? 'Scanning for a saved landmark or mapped AprilTag…' : 'Scanning for a saved landmark…';
        // Speech starts from the next camera result, not from a stored status snapshot.
    }
    bind('navigateBtn', () => beginNavigation($('destinationSelect').value));
    bind('stopNavBtn', stopNavigation);
    bind('testVoiceBtn', () => {
        audio.say('Audio is working. Forward. Turn left. Turn right. Destination reached.', {source: 'audio-test', force: true});
    });
    bind('repeatBtn', () => queueNavigation(true));
    bind('previewBtn', async () => {
        let destination = $('destinationSelect').value;
        if (destination.startsWith('tag:')) destination = graph().tags[destination.slice(4)].node;
        const params = new URLSearchParams({start: $('previewStart').value, destination, heading: $('previewHeading').value});
        const data = await api(`/data/preview?${params}`); $('previewSteps').replaceChildren();
        for (const step of data.steps) { const li = document.createElement('li'); li.textContent = step.instruction; $('previewSteps').append(li); }
        if (!data.reachable) throw new Error('No route. Add checkpoints and connections first.');
        notice(data.steps.length ? 'Preview ready. No live location was changed.' : 'Start and destination are the same checkpoint.');
    });
    bind('voiceBtn', async () => {
        const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Recognition) throw new Error('Speech recognition is unavailable in this browser. Use the destination list.');
        if (listening) return;
        recognition = new Recognition(); recognition.lang = 'en-IN'; recognition.interimResults = false;
        listening = true; resetSpeech(); $('voiceBtn').textContent = 'Listening…';
        recognition.onresult = async e => {
            try {
                const heard = e.results[0][0].transcript;
                const data = await api(`/navigation/search?voice=1&q=${encodeURIComponent(heard)}`);
                if (data.results.length === 1 && data.match_kind === 'exact') {
                    $('destinationSelect').value = data.results[0].id;
                    notice(`Selected ${data.results[0].label}. Press Start navigation.`);
                    audio.say(`${data.results[0].label} selected. Press start navigation.`, {source: 'app'});
                } else notice(`Heard “${heard}”. ${data.results.length ? 'More than one possible match.' : 'No exact saved destination matched.'} Choose from the destination list.`, true);
            } catch (err) { notice(err.message, true); }
        };
        recognition.onerror = e => notice(`Microphone: ${e.error}. Use the destination list or retry.`, true);
        recognition.onend = () => { listening = false; $('voiceBtn').textContent = 'Speak destination'; };
        try { recognition.start(); } catch (e) { listening = false; $('voiceBtn').textContent = 'Speak destination'; throw e; }
    });
    setInterval(() => {
        const state = audio.getState();
        $('speechValue').textContent = state.speaking || (navigating && state.routeHeld ? state.routeHeld : 'Idle');
        if (running && frameAt && performance.now() - frameAt > navigationFrameAgeMs) {
            delivered = ''; navAt = 0;
            $('sourceValue').textContent = 'Localisation stale — waiting for a fresh frame';
            if (navigating) speakStatus('stale-location', Object.keys(graph().tags).length ? 'Location updates are delayed. Pause and scan a saved landmark or mapped AprilTag.' : 'Location updates are delayed. Pause and scan a saved landmark.');
        }
    }, 500);
    window.addEventListener('beforeunload', () => { camera.stream?.getTracks().forEach(t => t.stop()); audio.reset(); });
    const dataReady = new Promise(resolve => run(async () => {
        try {
            saved = await api('/data'); render();
            notice(Object.keys(graph().nodes).length ? 'Saved data loaded. Record more checkpoints or start navigation.' : 'Start with Record Path. No test layout is assumed; your data will be saved automatically.');
        } finally { resolve(); }
    }));
    // Used by static/js/voice_start.js: pick a destination by id and start navigating.
    window.navigationFlow = {
        async startToDestination(id) {
            await dataReady;
            if (!saved) throw new Error('Saved routes could not be loaded.');
            if (busy) throw new Error('The app is still busy. Please try again in a moment.');
            if (![...$('destinationSelect').options].some(o => o.value === id)) throw new Error('That destination is not in the saved routes.');
            busy = true; controls();
            try { $('destinationSelect').value = id; await beginNavigation(id); }
            catch (err) { notice(err.message || String(err), true); throw err; }
            finally { busy = false; controls(); }
        },
    };
})();
