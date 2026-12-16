(function () {
    const els = {
        search: document.getElementById('destinationSearch'),
        results: document.getElementById('destinationResults'),
        routeBtn: document.getElementById('buildRouteBtn'),
        clearBtn: document.getElementById('clearRouteBtn'),
        routeStatus: document.getElementById('routeStatus'),
        routeDistance: document.getElementById('routeDistance'),
        instruction: document.getElementById('navigationInstruction'),
        heading: document.getElementById('headingValue'),
        svg: document.getElementById('navigationSvg'),
        currentDot: document.getElementById('currentPositionDot'),
        destinationDot: document.getElementById('destinationDot'),
        routeLine: document.getElementById('navigationRouteLine'),
    };

    if (!els.search) return;

    let selectedDestination = null;
    let selectedStart = null;
    let currentPosition = null;
    let currentHeading = 0;
    let route = null;
    let searchTimer = null;

    function setDot(dot, node) {
        if (!dot || !node) return;
        dot.setAttribute('cx', node.nx);
        dot.setAttribute('cy', node.ny);
        dot.style.display = 'block';
    }

    function hideDot(dot) {
        if (dot) dot.style.display = 'none';
    }

    function clearRoute() {
        route = null;
        selectedDestination = null;
        if (els.routeLine) els.routeLine.style.display = 'none';
        hideDot(els.destinationDot);
        els.routeDistance.textContent = '--';
        els.routeStatus.textContent = 'Choose a destination to build a route.';
        els.instruction.textContent = 'No active route.';
    }

    function renderSearchResults(results) {
        els.results.innerHTML = '';
        if (!results.length) {
            els.results.innerHTML = '<div class="navigation-result-empty">No matching destination.</div>';
            return;
        }
        results.forEach(node => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'navigation-result';
            const label = document.createElement('strong'); label.textContent = node.label;
            const detail = document.createElement('small'); detail.textContent = `${node.id} · ${node.type}`;
            button.append(label, detail);
            button.addEventListener('click', () => {
                selectedDestination = node;
                els.search.value = node.label;
                els.results.innerHTML = '';
                els.results.classList.add('hidden');
            });
            els.results.appendChild(button);
        });
        els.results.classList.remove('hidden');
    }

    async function searchDestinations(query) {
        if (!query.trim()) {
            els.results.innerHTML = '';
            els.results.classList.add('hidden');
            return;
        }
        try {
            const res = await fetch(`/navigation/search?q=${encodeURIComponent(query)}`);
            const data = await res.json();
            renderSearchResults(data.results || []);
        } catch (err) {
            els.routeStatus.textContent = 'Could not search destinations.';
        }
    }

    function normalizeDestinationText(text) {
        return String(text || '')
            .toLowerCase()
            .replace(/[^a-z0-9\s_-]/g, ' ')
            .replace(/[-_]/g, ' ')
            .replace(/\broom\b/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
    }

    // Speech recognition often hears room numbers as words, for example:
    // "B three thirteen", "A three twenty", or "B three one three".
    // Convert those common spoken forms into the graph's canonical IDs such
    // as B313 and A320 before asking the server to search.
    const NUMBER_WORDS = {
        zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5,
        six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11,
        twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16,
        seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20,
        thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70,
        eighty: 80, ninety: 90
    };

    function spokenNumberToDigits(words) {
        const tokens = String(words || '')
            .toLowerCase()
            .replace(/-/g, ' ')
            .replace(/\band\b/g, ' ')
            .split(/\s+/)
            .filter(Boolean);
        if (!tokens.length) return '';

        // Direct digit tokens: "3 1 3" -> "313".
        if (tokens.every(t => /^\d$/.test(t))) return tokens.join('');

        // Room-number speech is commonly split into hundreds/tens parts:
        // "three thirteen" -> 313, "three twenty" -> 320.
        if (tokens.length === 2 && tokens.every(t => t in NUMBER_WORDS)) {
            const first = NUMBER_WORDS[tokens[0]];
            const second = NUMBER_WORDS[tokens[1]];
            if (first < 10 && second >= 10) return String(first * 100 + second);
            if (first < 10 && second < 10) return `${first}${second}`;
        }

        // "three one three" -> 313.
        if (tokens.every(t => t in NUMBER_WORDS) && tokens.every(t => NUMBER_WORDS[t] < 10)) {
            return tokens.map(t => NUMBER_WORDS[t]).join('');
        }

        let total = 0;
        let current = 0;
        let sawNumber = false;
        for (const token of tokens) {
            if (token === 'hundred') {
                if (current === 0) current = 1;
                total += current * 100;
                current = 0;
                sawNumber = true;
                continue;
            }
            if (!(token in NUMBER_WORDS)) return '';
            current += NUMBER_WORDS[token];
            sawNumber = true;
        }
        return sawNumber ? String(total + current) : '';
    }

    function destinationQueryVariants(spoken) {
        const raw = normalizeDestinationText(spoken);
        const variants = new Set([raw]);
        const letterNormalized = raw.replace(/\bbee\b/g, 'b').replace(/\bay\b/g, 'a');
        if (letterNormalized !== raw) variants.add(letterNormalized);

        // Speech recognition may include command words such as "go to" or
        // a description such as "lab" after the room number.
        const cleaned = letterNormalized
            .replace(/\b(please|take me to|go to|navigate to|navigate|destination|the)\b/g, ' ')
            .replace(/\b(lab|faculty room|discussion area|meeting room)\b/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
        if (cleaned) variants.add(cleaned);

        // Already a normal room code: B313 / B 313 / B-313.
        const compact = cleaned.replace(/\s+/g, '');
        const codeMatch = compact.match(/^([ab])(\d{3})$/i);
        if (codeMatch) variants.add(`${codeMatch[1].toLowerCase()}${codeMatch[2]}`);

        // Letter followed by separate digits: "b 3 1 3".
        const splitDigits = cleaned.match(/^([ab])\s+(\d)\s*(\d)\s*(\d)$/i);
        if (splitDigits) variants.add(`${splitDigits[1].toLowerCase()}${splitDigits[2]}${splitDigits[3]}${splitDigits[4]}`);

        // Letter followed by spoken number words: "b three thirteen",
        // "a three twenty", "b three hundred thirteen".
        const wordMatch = cleaned.match(/^([ab])\s+(.+)$/i);
        if (wordMatch) {
            const digits = spokenNumberToDigits(wordMatch[2]);
            if (digits) {
                variants.add(`${wordMatch[1].toLowerCase()}${digits}`);
                variants.add(`${wordMatch[1].toLowerCase()} ${digits}`);
            }
        }

        // Extract a room code even if recognition added a phrase around it.
        const embeddedCode = raw.match(/\b([ab])\s*[- ]?\s*(\d{3})\b/i);
        if (embeddedCode) variants.add(`${embeddedCode[1].toLowerCase()}${embeddedCode[2]}`);

        return [...variants];
    }

    let lastSpeechResolved = null;
    let lastSpeechError = '';
    let lastSpeechErrorType = '';

    async function setDestinationFromSpeech(query, alternatives = []) {
        lastSpeechResolved = null;
        lastSpeechError = '';
        lastSpeechErrorType = '';
        selectedDestination = null;
        const candidates = [...new Set([query, ...(Array.isArray(alternatives) ? alternatives : [])]
            .map(t => String(t || '').trim()).filter(Boolean))].slice(0, 5);
        const checked = new Set();
        const choices = new Map();
        try {
            // Try every normalization of a transcript before the next transcript.
            // Ambiguous/partial matches never prevent a later exact alternative.
            for (const spoken of candidates) {
                for (const variant of [spoken, ...destinationQueryVariants(spoken)]) {
                    if (!variant || checked.has(variant)) continue;
                    checked.add(variant);
                    const response = await fetch(`/navigation/search?voice=1&q=${encodeURIComponent(variant)}`);
                    if (!response.ok) throw new Error(`Search failed (${response.status}).`);
                    const data = await response.json();
                    if (!data.success) throw new Error('Destination search failed.');
                    const results = data.results || [];
                    if (data.match_kind === 'exact' && results.length === 1) {
                        const node = results[0];
                        selectedDestination = node;
                        lastSpeechResolved = node;
                        els.search.value = node.label;
                        els.results.innerHTML = '';
                        els.results.classList.add('hidden');
                        return node;
                    }
                    if (data.match_kind === 'ambiguous') {
                        results.forEach(node => choices.set(node.id, node));
                    }
                }
            }
            lastSpeechErrorType = choices.size ? 'ambiguous' : 'not_found';
            lastSpeechError = choices.size
                ? 'Please say the full room number or destination name.'
                : 'I could not find that destination. Please say the full destination name again.';
            return null;
        } catch (err) {
            console.error('Voice destination search failed:', err);
            lastSpeechErrorType = 'service';
            lastSpeechError = 'Destination search is unavailable. Please try again.';
            return null;
        }
    }

    async function buildRoute() {
        return window.naturalNavigationController ? window.naturalNavigationController.build() : false;
    }

    els.search.addEventListener('input', () => {
        selectedDestination = null;
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => searchDestinations(els.search.value), 180);
    });

    els.routeBtn.addEventListener('click', buildRoute);
    els.clearBtn.addEventListener('click', clearRoute);

    els.results.classList.add('hidden');

    window.navigationApi = {
        buildRoute,
        clearRoute,
        getCurrentPosition: () => null,
        setDestinationFromSpeech,
        buildRouteFromSpeech: async (query, alternatives = []) => {
            const node = await setDestinationFromSpeech(query, alternatives);
            if (!node) return false;
            const ok = await buildRoute();
            if (!ok) {
                lastSpeechErrorType = 'route';
                lastSpeechError = `I found ${node.label}, but could not create the route. Please try again.`;
            }
            return ok;
        },
        getLastSpeechResolved: () => lastSpeechResolved,
        getLastSpeechError: () => lastSpeechError,
        getLastSpeechErrorType: () => lastSpeechErrorType,
    };
    // Read-only bridge for the separate natural-area navigation controller.
    window.naturalLandmarkNavigationBridge = {
        getSelectedDestination: () => selectedDestination,
    };
})();
