"""A few numbers that summarise a tagged film's emotion arc (Feature 12a).

Works on the per-scene curves (src/analysis/curves.py). A tagged scene's position
is its place among all of the film's headed scenes, scaled to 0..1, so a film with
~30 evenly spaced tagged scenes gives the same thirds as a fully tagged one.
"""
import math
from collections import Counter
from typing import get_args

from src.analysis import scene_tagger
from src.analysis.curves import FilmCurves, build_curves, read_analyses
from src.schemas.screenplay import Emotion, NarrativeFunction, Scene

MIN_ARC_SCENES = 20
SPAN_START = 0.1  # the first tagged scene must sit at or before this position
SPAN_END = 0.9  # and the last at or after this one
ROLLING_WINDOW = 5
FUNCTIONS: tuple[str, ...] = get_args(NarrativeFunction)
EMOTION_COUNT = len(get_args(Emotion))
ARC_FEATURES = ("valence_beginning", "valence_middle", "valence_end", "ending_shift", "turning_points",
                "emotion_diversity", *(f"{function}_share" for function in FUNCTIONS))


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def turning_points(valences: list[float], window: int = ROLLING_WINDOW) -> int:
    """Sign changes in the rolling mean of valence; zero means are skipped, so neutral runs are not turns."""
    means = [_mean(valences[i:i + window]) for i in range(len(valences) - window + 1)]
    signs = [1 if m > 0 else -1 for m in means if m != 0]
    return sum(a != b for a, b in zip(signs, signs[1:]))


def emotion_diversity(emotions: list[str]) -> float:
    """Shannon entropy of the emotions over log 7: 0 for one emotion, 1 for all seven equally."""
    counts = Counter(emotions).values()
    total = sum(counts)
    entropy = -sum(c / total * math.log(c / total) for c in counts)
    return abs(entropy) / math.log(EMOTION_COUNT)  # abs: one emotion gives -0.0


def arc_features(curves: FilmCurves) -> dict[str, float] | None:
    """The arc numbers, or None with fewer than MIN_ARC_SCENES tags or tags that do not span the film."""
    total = len(curves.scene_indexes)
    tagged = [(i / (total - 1) if total > 1 else 0.0, emotion, valence)
              for i, (emotion, valence) in enumerate(zip(curves.emotions, curves.valences)) if emotion is not None]
    if len(tagged) < MIN_ARC_SCENES or tagged[0][0] > SPAN_START or tagged[-1][0] < SPAN_END:
        return None
    valences = [valence for _, _, valence in tagged]
    thirds = [
        _mean([v for p, _, v in tagged if p < 1 / 3]),
        _mean([v for p, _, v in tagged if 1 / 3 <= p < 2 / 3]),
        _mean([v for p, _, v in tagged if p >= 2 / 3]),
    ]
    functions = Counter(curves.functions[i] for i, emotion in enumerate(curves.emotions) if emotion is not None)
    features = {
        "valence_beginning": thirds[0],
        "valence_middle": thirds[1],
        "valence_end": thirds[2],
        "ending_shift": thirds[2] - thirds[1],
        "turning_points": float(turning_points(valences)),
        "emotion_diversity": emotion_diversity([emotion for _, emotion, _ in tagged]),
    }
    features.update({f"{function}_share": functions[function] / len(tagged) for function in FUNCTIONS})
    return features


def film_arc(imdb_id: str, scenes: list[Scene]) -> tuple[bool, dict[str, float] | None]:
    """Whether a dataset film has saved scene tags, and its arc numbers (None with too few or unspread tags).

    An invalid tag file raises ValueError naming its path.
    """
    headed = [scene for scene in scenes if scene.heading]
    analyses = read_analyses(scene_tagger.OUTPUT_DIR / f"{imdb_id}.jsonl", {scene.index for scene in headed})
    return bool(analyses), arc_features(build_curves(headed, analyses)) if analyses else None
