import math

import pytest

from src.analysis.arc import (ARC_FEATURES, MIN_ARC_SCENES, arc_features, emotion_diversity, turning_points)
from src.analysis.curves import VALENCE_SIGN, FilmCurves


def curves(total, tags):
    """tags: {position: (emotion, intensity, function)} over `total` headed scenes."""
    rows = [tags.get(i) for i in range(total)]
    return FilmCurves(
        scene_indexes=list(range(total)),
        words=[10] * total,
        emotions=[r[0] if r else None for r in rows],
        intensities=[r[1] if r else None for r in rows],
        valences=[VALENCE_SIGN[r[0]] * r[1] if r else None for r in rows],
        functions=[r[2] if r else None for r in rows],
    )


def third_arc(position, total):
    """Joy in the first third, neutral in the middle, sadness in the last."""
    if position / (total - 1) < 1 / 3:
        return ("joy", 0.8, "setup")
    if position / (total - 1) < 2 / 3:
        return ("neutral", 0.5, "conflict")
    return ("sadness", 0.6, "resolution")


def spread(total, count):
    step = (total - 1) / (count - 1)
    return [round(i * step) for i in range(count)]


def test_thirds_use_position_among_all_headed_scenes():
    full = arc_features(curves(150, {i: third_arc(i, 150) for i in range(150)}))
    sampled = arc_features(curves(150, {i: third_arc(i, 150) for i in spread(150, 30)}))
    for name in ("valence_beginning", "valence_middle", "valence_end", "ending_shift"):
        assert sampled[name] == pytest.approx(full[name])
    assert (full["valence_beginning"], full["valence_middle"], full["valence_end"]) == pytest.approx((0.8, 0.0, -0.6))
    assert full["ending_shift"] == pytest.approx(-0.6)


def test_turning_points_skip_zero_means():
    assert turning_points([1.0] * 5 + [-1.0] * 5, window=1) == 1
    assert turning_points([1.0, 0.0, 0.0, 1.0, -1.0], window=1) == 1  # zeros between two positives are no turn
    assert turning_points([0.0] * 10) == 0
    assert turning_points([1.0] * 10 + [-1.0] * 10 + [1.0] * 10) == 2  # window 5 smooths but keeps both turns


def test_emotion_diversity_runs_from_zero_to_one():
    assert emotion_diversity(["joy"] * 20) == 0.0
    assert str(emotion_diversity(["joy"] * 20)) == "0.0"  # not -0.0
    seven = ["anger", "disgust", "fear", "joy", "sadness", "surprise", "neutral"]
    assert emotion_diversity(seven * 3) == pytest.approx(1.0)
    assert 0 < emotion_diversity(["joy", "fear"] * 10) == pytest.approx(math.log(2) / math.log(7))


def test_shares_sum_to_one_and_every_feature_is_present():
    result = arc_features(curves(60, {i: third_arc(i, 60) for i in range(0, 60, 2)} | {59: third_arc(59, 60)}))
    assert set(result) == set(ARC_FEATURES)
    shares = [result[name] for name in ARC_FEATURES if name.endswith("_share")]
    assert len(shares) == 7 and sum(shares) == pytest.approx(1.0)
    assert result["setup_share"] > 0 and result["action_share"] == 0


def test_no_arc_with_too_few_or_unspread_tags():
    few = spread(100, MIN_ARC_SCENES - 1)
    assert arc_features(curves(100, {i: third_arc(i, 100) for i in few})) is None
    assert arc_features(curves(100, {i: third_arc(i, 100) for i in spread(100, MIN_ARC_SCENES)})) is not None
    first_half = {i: third_arc(i, 100) for i in range(50)}
    assert arc_features(curves(100, first_half)) is None
    late_start = {i: third_arc(i, 100) for i in range(15, 100)}
    assert arc_features(curves(100, late_start)) is None
