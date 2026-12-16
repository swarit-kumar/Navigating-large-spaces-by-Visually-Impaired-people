// Verify first use prefers the rear camera even before the browser exposes labels.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
(async () => {
    let constraints, stops = 0;
    const track = {stop() { stops++; }, getSettings() { return {deviceId: 'back'}; }};
    const context = {window: {}, console, document: {createElement() { return {}; }},
        navigator: {mediaDevices: {
            enumerateDevices: async () => [{kind: 'videoinput', deviceId: 'front'}, {kind: 'videoinput', deviceId: 'back'}],
            getUserMedia: async options => { constraints = options; return {getTracks: () => [track], getVideoTracks: () => [track]}; },
        }}};
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/js/obstacle.js'), 'utf8'), context);
    const camera = context.window.obstacleApi;
    const select = {value: 'front', appendChild() {}}, video = {play: async () => {}};
    await camera.listCameras(select);
    await camera.startCamera(video, select);
    assert.equal(constraints.video.facingMode.ideal, 'environment');
    await camera.listCameras(select);
    assert.equal(select.value, 'back');
    camera.selectedDeviceId = 'front';
    await camera.startCamera(video, select);
    assert.equal(constraints.video.deviceId.exact, 'front');
    assert.equal(stops, 1);
    console.log('Phone camera selection passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
