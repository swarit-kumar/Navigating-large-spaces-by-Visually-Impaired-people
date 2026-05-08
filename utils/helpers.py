from collections import Counter


def majority_vote(values, default=None):
    if not values:
        return default
    return Counter(values).most_common(1)[0][0]
