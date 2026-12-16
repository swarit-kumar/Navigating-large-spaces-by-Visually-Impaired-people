"""Deterministic voice destination matching; typed search is unchanged.

Adopts phrase/synonym handling from the teammate's voice fix. A voice route
requires one exact normalized ID, label or alias. Partial/fuzzy room guesses
never silently become destinations.
"""
import re


_FILLERS = {'please', 'the', 'to', 'me', 'take', 'go', 'navigate', 'navigation',
            'destination', 'want', 'need', 'find', 'show', 'where', 'is', 'i',
            'my', 'of', 'for', 'at', 'in', 'can', 'you', 'guide', 'direct', 'directions'}
_SYNONYMS = {'washrooms':'washroom', 'restroom':'washroom', 'restrooms':'washroom',
             'bathroom':'washroom', 'bathrooms':'washroom', 'toilet':'washroom',
             'toilets':'washroom', 'loo':'washroom', 'wc':'washroom',
             'lifts':'lift', 'elevators':'elevator', 'lobbies':'lobby',
             'stair':'stairs', 'stairway':'stairs', 'staircases':'staircase',
             'labs':'lab', 'laboratory':'lab'}
_EXTRA_ALIASES = {'LIFT_LOBBY': ['lobby']}


def normalize_voice(text):
    text = re.sub(r'[^a-z0-9\s]', ' ', str(text or '').lower())
    text = re.sub(r'\broom\s+(?=[ab]?\s*\d)', '', text)
    for pattern, replacement in [
        (r'\bwash\s+rooms?\b', 'washroom'),
        (r'\brest\s+rooms?\b', 'restroom'),
        (r'\bbath\s+rooms?\b', 'bathroom'),
        (r'\bstair\s+case\b', 'staircase'),
    ]:
        text = re.sub(pattern, replacement, text)
    return ' '.join(_SYNONYMS.get(word, word) for word in text.split() if word not in _FILLERS)


def search_voice(query, pool=None):
    q = normalize_voice(query)
    if not q:
        return [], 'not_found'
    pool = pool or []
    texts = {n['id']: {normalize_voice(t) for t in [n['id'], n['label'], *n['aliases'], *_EXTRA_ALIASES.get(n['id'], [])]} for n in pool}
    compact = q.replace(' ', '')
    exact = [n for n in pool if any(compact == t.replace(' ', '') for t in texts[n['id']] if t)]
    if exact:
        return exact, 'exact' if len(exact) == 1 else 'ambiguous'
    # Incomplete or nonexistent numeric IDs must not resolve by substring.
    if any(c.isdigit() for c in q):
        return [], 'not_found'
    candidates = [n for n in pool if any(q in t for t in texts[n['id']])]
    # Candidates are only clarification choices, never automatic route targets.
    return candidates, 'ambiguous' if candidates else 'not_found'
