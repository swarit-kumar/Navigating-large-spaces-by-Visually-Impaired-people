// Shared FIFO audio. Priority/TTL fields from older callers are intentionally ignored.
// Every accepted message waits its turn and is allowed to finish completely.
(function () {
    'use strict';
    const pending = [];
    let current = null, detectionEnabled = true;
    const isDetection = source => ['detection', 'obstacle', 'wall'].includes(source);

    function drain() {
        if (current || !pending.length) return;
        const message = pending.shift();
        current = message;
        let finished = false;
        const finish = ok => {
            if (finished) return;
            finished = true;
            current = null;
            try { message.onEnd?.(ok); } finally { drain(); }
        };
        if (!window.speechSynthesis) { finish(false); return; }
        const utterance = new SpeechSynthesisUtterance(message.text);
        utterance.lang = 'en-IN'; utterance.rate = .95; utterance.volume = 1;
        utterance.onstart = () => message.onStart?.();
        utterance.onend = () => finish(true);
        utterance.onerror = () => finish(false);
        try {
            window.speechSynthesis.resume();
            window.speechSynthesis.speak(utterance);
        } catch (_) { finish(false); }
    }
    function say(text, options = {}) {
        if (!text || (options.isValid && !options.isValid())) return;
        const source = options.source || 'app';
        // Polling may submit the same instruction each camera frame. Keep one
        // copy while queued/playing, but retain every distinct announcement.
        const duplicate = [current, ...pending].find(m => m && m.source === source && m.text === text);
        if (duplicate) {
            duplicate.onEnd = options.onEnd || duplicate.onEnd;
            return;
        }
        pending.push({text, source, onStart: options.onStart, onEnd: options.onEnd});
        drain();
    }
    function removePending(predicate) {
        for (let i = pending.length - 1; i >= 0; --i) {
            if (predicate(pending[i])) pending.splice(i, 1);
        }
        // The active message is never cancelled, even when the user stops.
    }
    function updateDetection(data) {
        if (!detectionEnabled) return;
        if (Array.isArray(data.speech_messages)) {
            for (const message of data.speech_messages) say(message.text, {source: message.source || 'detection'});
        } else if (data.should_speak && data.speech_text) {
            say(data.speech_text, {source: 'detection'});
        }
    }
    window.feedbackAudio = {
        say, updateDetection,
        cancelSource: source => removePending(m => m.source === source),
        reset: () => { pending.length = 0; },
        setDetectionEnabled: enabled => {
            detectionEnabled = Boolean(enabled);
            if (!detectionEnabled) removePending(m => isDetection(m.source));
        },
        stopDetection: () => removePending(m => isDetection(m.source)),
        // Freshness/scene changes never cancel accepted speech or block routes.
        invalidateDetection: () => {},
        setHazard: () => {}, getHazard: () => 0,
        isSpeaking: () => Boolean(current),
        getState: () => ({speaking: current?.text || '', queued: pending.map(m => m.text), routeHeld: ''}),
    };
})();
