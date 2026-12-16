// Integration tests for the additive adapter; original voice/detection suites
// independently execute the unchanged production implementations.
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, '../static/js/natural_landmarks.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness(referenceCount = 3) {
    const elements = new Map(), timers = [], calls = [], spoken = [];
    function element(id) {
        if (!elements.has(id)) elements.set(id, {
            textContent: '', value: '', style: {}, dataset: {}, handlers: {}, children: [], attrs: {},
            classList: { contains: () => false },
            addEventListener(event, fn, capture) { (this.handlers[event] ||= []).push({fn, capture}); },
            replaceChildren() { this.children = []; }, appendChild(child) { this.children.push(child); },
            setAttribute(k, v) { this.attrs[k] = v; },
        });
        return elements.get(id);
    }
    const data = () => ({success: true, reference_count: referenceCount, warnings: [],
        areas: {P1: {label: 'West'}, P2: {label: 'East'}}, tags: {},
        natural: {reference_count: referenceCount, status: 'CONFIRMED', matches: 50, inliers: 45,
                  confirmed_this_frame: true},
        hybrid: {current_area: 'P1', area_label: 'West', area_is_last_known: false},
        natural_navigation: {active: false, instruction: 'Choose a destination.', route: []}});
    const state = {legacySpeech: 0, legacyBuild: 0, resolved: [], confirmations: [], originalResults: [],
                   reject: false, ambiguous: false, delayFrame: null, data};
    const window = {
        localizationApi: {isRunning: false,
            startLocalizationLoop(video, canvas, callbacks) { state.callbacks = callbacks; },
        },
        navigationApi: {
            buildRouteFromSpeech: async () => { state.legacySpeech++; return true; },
            buildRoute: async () => { state.legacyBuild++; return true; },
            clearRoute() {}, getLastSpeechError: () => '', getLastSpeechErrorType: () => '',
            setDestinationFromSpeech: async (q, a) => {
                state.resolved.push([q, a]);
                return state.ambiguous ? null : {id: 'B313', label: 'B-313 Lab'};
            },
        },
        naturalLandmarkAppBridge: {confirmArea: a => state.confirmations.push(a), renderAprilTag() {}},
        naturalLandmarkNavigationBridge: {getSelectedDestination: () => ({id: 'B313'})},
        obstacleApi: {isDetecting: false},
        feedbackAudio: {say: (...args) => spoken.push(args), cancelSource: () => {}, isSpeaking: () => false,
                        setHazard: p => { state.originalHazard = p; }},
    };
    const video = element('video');
    Object.assign(video, {videoWidth: 640, videoHeight: 480, srcObject: {id: 'same-stream'}});
    const context = vm.createContext({window, console, performance: {now: () => 100},
        document: {getElementById: element, createElement: tag => tag === 'canvas'
            ? {getContext: () => ({drawImage() {}}), toBlob: cb => cb({})} : {}},
        setTimeout: fn => { timers.push(fn); return timers.length; },
        FormData: class { append() {} },
        fetch: async (url, opts = {}) => {
            calls.push({url, opts});
            if (url === '/natural/status') return {ok: true, json: async () => data()};
            if (url === '/localize') {
                if (state.delayFrame) await state.delayFrame;
                const response = data(); response.status = 'NO_TAG'; response.best_tag_id = null;
                return {ok: true, json: async () => response};
            }
            if (url === '/natural/destination') {
                if (state.reject) return {ok: false, json: async () => ({success: false, error: 'Configure destination area.'})};
                const result = data();
                if (opts.method !== 'DELETE') result.natural_navigation = {active: true, destination: {label: 'B313'},
                    instruction: 'Proceed toward East.', route: ['P1','P2'], arrived: false};
                return {ok: true, json: async () => result};
            }
            throw new Error('Unexpected API '+url);
        },
    });
    vm.runInContext(source, context);
    return {window, element, calls, timers, spoken, state};
}

(async () => {
    let h = harness(0); await flush();
    assert.equal(await h.window.navigationApi.buildRouteFromSpeech('B three thirteen'), true);
    assert.equal(h.state.legacySpeech, 0);
    assert.equal(h.state.resolved.length, 1);
    assert.equal(await h.window.navigationApi.buildRoute(), true);
    assert.equal(h.state.legacyBuild, 0);
    console.log('PASS no-reference mode uses configured tag and landmark routes');

    h = harness(); await flush();
    assert.equal(h.state.confirmations.length, 0, 'status snapshot must not unlock startup');
    const received = [];
    h.window.localizationApi.startLocalizationLoop({}, {}, {onResult: d => received.push(d)});
    const frame = {...h.state.data(), status: 'NO_TAG', best_tag_id: null};
    h.state.callbacks.onResult(frame);
    assert.equal(received[0], frame);
    assert.equal(received[0].status, 'NO_TAG');
    assert.equal(received[0].best_tag_id, null);
    assert.deepEqual(h.state.confirmations, ['West']);
    console.log('PASS same-frame handoff preserves AprilTag fields and original callback');

    assert.equal(await h.window.navigationApi.buildRouteFromSpeech('B three thirteen', ['B313']), true);
    assert.deepEqual(h.state.resolved[0], ['B three thirteen', ['B313']]);
    let routeCalls = h.calls.filter(x => x.url === '/natural/destination');
    assert.deepEqual(JSON.parse(routeCalls[0].opts.body), {type: 'node', id: 'B313'});
    assert.equal(h.state.legacySpeech, 0);
    assert.equal(h.element('navigationInstruction').textContent, 'Proceed toward East.');

    assert.equal(h.spoken.length, 0, 'do not interrupt destination microphone phase');
    console.log('PASS voice matching delegates canonical destination to area router');

    h.state.ambiguous = true;
    assert.equal(await h.window.navigationApi.buildRouteFromSpeech('lab'), false);
    assert.equal(h.calls.filter(x => x.url === '/natural/destination').length, routeCalls.length);
    h.state.ambiguous = false; h.state.reject = true;
    assert.equal(await h.window.navigationApi.buildRouteFromSpeech('B313'), false);
    assert.equal(h.window.navigationApi.getLastSpeechError(), 'Configure destination area.');
    assert.equal(h.window.navigationApi.getLastSpeechErrorType(), 'route');
    console.log('PASS ambiguous voice input and missing-map errors retain retry flow');

    h.state.reject = false;
    h.window.feedbackAudio.setHazard(3);
    assert.equal(h.state.originalHazard, 3);
    h.window.obstacleApi.isDetecting = true;
    const navData = h.state.data();
    navData.natural_navigation = {active: true, destination: {label: 'B313'}, route: ['P1','P2'], instruction: 'Proceed toward East.'};
    h.state.callbacks.onResult(navData);
    assert.equal(h.spoken.length, 1, 'submit route to scheduler even when hazard exists');
    h.spoken[0][1].onEnd(false);
    h.window.feedbackAudio.setHazard(0);
    h.state.callbacks.onResult(navData);
    assert.equal(h.spoken.length, 2, 'interrupted instruction remains eligible');
    assert.equal(h.spoken[0][1].priority, 2);
    h.spoken[1][1].onEnd(true);
    h.state.callbacks.onResult(navData);
    assert.equal(h.spoken.length, 2, 'completed instruction is not repeated');
    const oldValid = h.spoken[1][1].isValid;
    const changed = {...navData, natural_navigation: {...navData.natural_navigation, instruction: 'Turn left.'}};
    h.state.callbacks.onResult(changed);
    assert.equal(oldValid(), false, 'route change invalidates old instruction');
    console.log('PASS route submission, delivery acknowledgements and stale instruction cancellation');

    let release;
    h.state.delayFrame = new Promise(resolve => { release = resolve; });
    const confirmations = h.state.confirmations.length;
    const pending = h.timers.shift()(); await flush();
    assert.equal(h.calls.filter(x => x.url === '/localize').length, 1);
    h.window.obstacleApi.isDetecting = false;
    for (const cb of h.element('stopDetectionBtn').handlers.click) cb.fn();
    release(); await pending;
    assert.equal(h.state.confirmations.length, confirmations, 'ignore result after stop');
    assert.ok(h.timers.length);
    assert.equal(h.calls.filter(x => x.url === '/detect').length, 0);
    await h.window.navigationApi.clearRoute();
    assert.equal(h.calls.at(-1).opts.method, 'DELETE');
    console.log('PASS navigation scanning uses localization only, rejects stopped results, and clears routes');
})().catch(err => { console.error(err); process.exitCode = 1; });
