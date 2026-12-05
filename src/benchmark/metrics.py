"""Agreement metrics over (human, model) label pairs (Feature 3b)."""
import math
from collections import Counter
from collections.abc import Sequence

Pair = tuple[str, str]  # (human label, model label)


def accuracy(pairs: Sequence[Pair]) -> float:
    if not pairs:
        raise ValueError("accuracy needs at least one pair")
    return sum(human == model for human, model in pairs) / len(pairs)


def cohen_kappa(pairs: Sequence[Pair]) -> float | None:
    """Chance-corrected agreement; None when chance agreement is already 1 (undefined)."""
    if not pairs:
        raise ValueError("cohen_kappa needs at least one pair")
    n = len(pairs)
    observed = accuracy(pairs)
    human_counts = Counter(human for human, _ in pairs)
    model_counts = Counter(model for _, model in pairs)
    expected = sum(human_counts[label] * model_counts[label] for label in human_counts) / (n * n)
    if math.isclose(expected, 1.0):
        return None
    return (observed - expected) / (1 - expected)


def confusion(pairs: Sequence[Pair], labels: Sequence[str]) -> dict[str, dict[str, int]]:
    """Counts with rows = human label, columns = model label, over the full label set."""
    table = {human: {model: 0 for model in labels} for human in labels}
    for human, model in pairs:
        if human not in table or model not in table:
            raise ValueError(f"unknown label in pair ({human!r}, {model!r})")
        table[human][model] += 1
    return table
