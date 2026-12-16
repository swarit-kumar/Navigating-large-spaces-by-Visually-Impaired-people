// Runs the real static/js/voice_start.js in a Node VM with a stub DOM, stub speech
// recognition and stub backend. Run with: node tests/test_voice_start.js
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..');
const code = fs.readFileSync(path.join(root, 'static/js/voice_start.js'), 'utf8');

function harness({mode = 'normal', recognition = true, search, startToDestination} = {}) {
  const els = new Map(), spoken = [], state = {recognitions: [], started: []};
  function el(id, hidden = false) {
    if (!els.has(id)) {
      const cls = new Set(hidden ? ['hidden'] : []), handlers = {};
      els.set(id, {id, textContent: '', handlers, focus() {},
        classList: {add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c),
          toggle: (c, on) => on ? cls.add(c) : cls.delete(c)},
        addEventListener(type, fn) { handlers[type] = fn; },
        removeEventListener(type) { delete handlers[type]; }});
    }
    return els.get(id);
  }
  ['startOverlay', 'micButton', 'voiceStatus'].forEach(id => el(id));
  el('appShell', true); el('voiceScreen', true);
  const body = el('body'); body.classList.add(mode === 'normal' ? 'mode-normal' : 'mode-developer');
  const window = {
    addEventListener() {},
    feedbackAudio: {say: text => spoken.push(text), reset() {}, isSpeaking: () => false},
    navigationFlow: {startToDestination: async id => { state.started.push(id); if (startToDestination) await startToDestination(id); }},
  };
  if (recognition) window.SpeechRecognition = function () {
    this.start = () => { state.recognitions.push(this); this.onstart && this.onstart(); };
    this.abort = () => {};
  };
  const context = vm.createContext({window, document: {getElementById: el, body}, console,
    fetch: async url => {
      const q = new URL(url, 'http://local').searchParams.get('q');
      return {ok: true, json: async () => (search ? search(q) : {results: [], match_kind: 'not_found'})};
    }});
  vm.runInContext(code, context);
  const tick = () => new Promise(r => setImmediate(r));
  const hidden = id => el(id).classList.contains('hidden');
  return {el, spoken, state, tick, hidden,
    tapStart: () => el('startOverlay').handlers.click(),
    tapMic: () => el('micButton').handlers.click(),
    hear: async (...alts) => {
      const r = state.recognitions.at(-1);
      r.onresult({results: [alts.map(transcript => ({transcript}))]}); r.onend(); await tick(); await tick();
    },
    fail: async error => { const r = state.recognitions.at(-1); r.onerror({error}); r.onend(); await tick(); }};
}
const exact = (id, label) => () => ({success: true, match_kind: 'exact', results: [{id, label}]});

(async () => {
  let n = 0, h;

  // Normal mode: start tap opens the mic screen and prompts the user.
  h = harness(); h.tapStart();
  assert.ok(h.hidden('startOverlay') && !h.hidden('voiceScreen') && !h.hidden('appShell'));
  assert.ok(h.spoken.includes('Tap in the center of the screen to tell your destination.')); n++;

  // Developer mode: old behaviour, no mic screen.
  h = harness({mode: 'developer'}); h.tapStart();
  assert.ok(h.hidden('startOverlay') && h.hidden('voiceScreen') && !h.hidden('appShell')); n++;

  // Spoken destination starts navigation automatically and closes the mic screen.
  h = harness({search: exact('A301', 'A301')}); h.tapStart(); h.tapMic();
  assert.equal(h.state.recognitions.length, 1);
  await h.hear('A three zero one');
  assert.deepEqual(h.state.started, ['A301']); assert.ok(h.hidden('voiceScreen')); n++;

  // A later alternative can supply the exact match.
  h = harness({search: q => q === 'a 301' ? {match_kind: 'exact', results: [{id: 'A301', label: 'A301'}]} : {match_kind: 'not_found', results: []}});
  h.tapStart(); h.tapMic(); await h.hear('hey three oh one', 'a 301');
  assert.deepEqual(h.state.started, ['A301']); n++;

  // No match: stay on the mic screen, ask again, never start a route.
  h = harness(); h.tapStart(); h.tapMic(); await h.hear('banana');
  assert.deepEqual(h.state.started, []); assert.ok(!h.hidden('voiceScreen'));
  assert.ok(h.spoken.some(t => t.includes('could not find banana'))); n++;

  // Ambiguous match is never auto-selected.
  h = harness({search: () => ({match_kind: 'ambiguous', results: [{id: 'A302', label: 'A302'}, {id: 'A303', label: 'A303'}]})});
  h.tapStart(); h.tapMic(); await h.hear('room');
  assert.deepEqual(h.state.started, []); assert.ok(h.spoken.some(t => t.includes('more than one match: A302, A303'))); n++;

  // Microphone errors are spoken, and the user can retry.
  h = harness(); h.tapStart(); h.tapMic(); await h.fail('not-allowed');
  assert.ok(h.spoken.some(t => t.includes('Microphone access is blocked')));
  h.tapMic(); assert.equal(h.state.recognitions.length, 2);
  await h.fail('no-speech'); assert.ok(h.spoken.some(t => t.includes('did not hear anything'))); n++;

  // Navigation failure keeps the mic screen open with a spoken reason.
  h = harness({search: exact('A301', 'A301'), startToDestination: async () => { throw new Error('Could not open the webcam.'); }});
  h.tapStart(); h.tapMic(); await h.hear('A301');
  assert.ok(!h.hidden('voiceScreen')); assert.ok(h.spoken.some(t => t.includes('Could not open the webcam.'))); n++;

  // Browser without speech recognition falls back to the normal screen.
  h = harness({recognition: false}); h.tapStart(); h.tapMic();
  assert.ok(h.hidden('voiceScreen') && !h.hidden('appShell')); n++;

  console.log(`PASS ${n} voice start-screen scenarios`);
})().catch(e => { console.error(e); process.exitCode = 1; });
