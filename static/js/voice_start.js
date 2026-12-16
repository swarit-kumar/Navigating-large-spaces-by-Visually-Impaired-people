// Start flow for Normal mode:
//   black "tap anywhere" screen -> full-screen mic screen -> user taps and says a
//   destination -> navigation starts automatically.
// In Developer mode the old behaviour is kept: the first tap opens the full app.
(function () {
    'use strict';
    const $ = id => document.getElementById(id);
    const overlay = $('startOverlay'), appShell = $('appShell');
    const voiceScreen = $('voiceScreen'), micButton = $('micButton'), voiceStatus = $('voiceStatus');
    if (!overlay || !appShell) return;

    const START_PROMPT = 'Tap anywhere to start the navigation.';
    const VOICE_PROMPT = 'Tap in the center of the screen to tell your destination.';
    const RETRY = 'Tap in the center of the screen and say your destination again.';
    let started = false, listening = false, busy = false, recognition = null, audioCtx = null;

    const audio = () => window.feedbackAudio;
    function say(text, options = {}) {
        if (audio() && audio().say) audio().say(text, {source: 'voice-screen', ...options});
        else if ('speechSynthesis' in window) {
            const u = new SpeechSynthesisUtterance(text); u.lang = 'en-IN'; window.speechSynthesis.speak(u);
        }
    }
    // Stop prompts that are still playing so the microphone does not hear them.
    function silence() {
        if (audio() && audio().reset) audio().reset();
        if (window.speechSynthesis && (!audio() || audio().isSpeaking())) window.speechSynthesis.cancel();
    }
    function setStatus(text) { if (voiceStatus) voiceStatus.textContent = text; }
    function setState(state) {
        voiceScreen.classList.toggle('listening', state === 'listening');
        voiceScreen.classList.toggle('busy', state === 'busy');
    }
    function beep() {
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext; if (!Ctx) return;
            audioCtx = audioCtx || new Ctx();
            const osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
            osc.frequency.value = 880; gain.gain.value = 0.12;
            osc.connect(gain); gain.connect(audioCtx.destination);
            osc.start(); osc.stop(audioCtx.currentTime + 0.12);
        } catch (_) { /* the beep is only a cue */ }
    }

    // ---- Start screen ----
    function showApp() { overlay.classList.add('hidden'); voiceScreen?.classList.add('hidden'); appShell.classList.remove('hidden'); }
    function showVoiceScreen() {
        overlay.classList.add('hidden');
        voiceScreen.classList.remove('hidden');
        setStatus('Tap the microphone and say your destination');
        silence();
        say(VOICE_PROMPT);
        micButton.focus({preventScroll: true});
    }
    function start() {
        if (started) return;
        started = true;
        overlay.removeEventListener('click', start);
        overlay.removeEventListener('keydown', onKeyDown);
        if (voiceScreen && document.body.classList.contains('mode-normal')) {
            // Render the app behind the mic screen so the camera view is ready when navigation starts.
            appShell.classList.remove('hidden');
            showVoiceScreen();
        } else showApp();
    }
    function onKeyDown(event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); start(); }
    }
    overlay.addEventListener('click', start);
    overlay.addEventListener('keydown', onKeyDown);
    window.addEventListener('load', () => say(START_PROMPT, {source: 'start-screen'}), {once: true});
    overlay.addEventListener('pointerdown', () => {
        if (!started && audio() && !audio().isSpeaking()) say(START_PROMPT, {source: 'start-screen'});
    }, {once: true});
    if (!voiceScreen || !micButton) return;

    // ---- Destination by voice ----
    async function search(query) {
        const response = await fetch(`/navigation/search?voice=1&q=${encodeURIComponent(query)}`);
        if (!response.ok) throw new Error('The destination service is not responding.');
        return response.json();
    }
    // Try every recognition alternative; only one exact saved destination may start a route.
    async function resolve(transcripts) {
        let candidates = [];
        for (const heard of transcripts) {
            const data = await search(heard);
            const results = data.results || [];
            if (results.length === 1 && data.match_kind === 'exact') return {destination: results[0]};
            if (!candidates.length && results.length) candidates = results;
        }
        return {candidates};
    }
    function retry(spoken, shown) {
        busy = false; setState('idle');
        setStatus(shown || 'Tap the microphone and say your destination');
        say(spoken);
    }
    async function handleSpeech(transcripts) {
        busy = true; setState('busy'); setStatus('Finding your destination…');
        try {
            const {destination, candidates} = await resolve(transcripts);
            if (!destination) {
                const heard = transcripts[0];
                if (candidates.length) {
                    const names = candidates.slice(0, 3).map(c => c.label).join(', ');
                    return retry(`I found more than one match: ${names}. ${RETRY}`, 'More than one match. Try again.');
                }
                return retry(`I could not find ${heard}. ${RETRY}`, `Could not find "${heard}". Try again.`);
            }
            setStatus(`Starting navigation to ${destination.label}…`);
            say(`${destination.label} selected.`);
            await window.navigationFlow.startToDestination(destination.id);
            voiceScreen.classList.add('hidden');   // navigation is running; show the camera/navigation view
            busy = false; setState('idle');
        } catch (err) {
            retry(`${(err && err.message) || 'Something went wrong.'} ${RETRY}`, (err && err.message) || 'Something went wrong. Try again.');
        }
    }
    const ERRORS = {
        'no-speech': `I did not hear anything. ${RETRY}`,
        'not-allowed': 'Microphone access is blocked. Please allow the microphone in your browser, then tap the center of the screen.',
        'service-not-allowed': 'Microphone access is blocked. Please allow the microphone in your browser, then tap the center of the screen.',
        'audio-capture': 'No microphone was found. Please connect a microphone and try again.',
        'network': 'Voice recognition needs an internet connection. Please check it and try again.',
    };
    function listen() {
        if (listening || busy) return;
        const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Recognition) {
            say('Voice input is not supported in this browser. Opening the manual screen.');
            showApp(); return;
        }
        silence();   // the mic must not pick up our own prompt
        let handled = false;
        recognition = new Recognition();
        recognition.lang = 'en-IN'; recognition.interimResults = false; recognition.maxAlternatives = 3;
        recognition.onstart = () => { listening = true; setState('listening'); setStatus('Listening… say your destination'); beep(); };
        recognition.onresult = e => {
            handled = true;
            const transcripts = Array.from(e.results[0] || []).map(a => a.transcript).filter(Boolean);
            if (transcripts.length) handleSpeech(transcripts); else retry(`I did not catch that. ${RETRY}`);
        };
        recognition.onerror = e => {
            if (handled || e.error === 'aborted') return;
            handled = true;
            retry(ERRORS[e.error] || `I could not hear you. ${RETRY}`, 'Could not hear you. Try again.');
        };
        recognition.onend = () => {
            listening = false;
            if (!handled) { handled = true; retry(`I did not catch that. ${RETRY}`); }
            else if (!busy) setState('idle');
        };
        try { recognition.start(); }
        catch (err) { listening = false; retry(`Could not start the microphone. ${RETRY}`); }
    }
    micButton.addEventListener('click', listen);
})();
