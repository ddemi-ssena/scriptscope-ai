import math

import pytest

from src.reception.features import FEATURE_NAMES, script_features
from src.schemas.screenplay import Scene


def scene(index, heading, words, **counts):
    return Scene(index=index, heading=heading, text=" ".join(["w"] * words),
                 characters=list(counts), speech_counts=counts)


def film():
    return [
        Scene(index=0, heading="", text="TITLE PAGE " * 50),  # front matter, dropped
        scene(1, "INT. A - DAY", 10, ANNA=2, BOB=1),
        scene(2, "EXT. B - NIGHT", 600),
        scene(3, "INT. C - NIGHT", 40, ANNA=1, CARL=1, DAN=1),
        scene(4, "EXT. D - DAY", 150, BOB=2),
    ]


def test_features_on_a_small_film():
    f = script_features(film())
    words = [10, 600, 40, 150]
    mean = sum(words) / 4
    assert f["scene_count"] == 4
    assert f["total_words"] == 800
    assert f["mean_scene_words"] == mean
    assert f["median_scene_words"] == 95
    assert f["scene_words_cv"] == pytest.approx(math.sqrt(sum((w - mean) ** 2 for w in words) / 4) / mean)
    assert f["short_scene_share"] == 0.5
    assert f["long_scene_share"] == 0.25
    assert f["int_share"] == 0.5
    assert f["night_share"] == 0.5
    assert f["speeches_per_scene"] == 8 / 4
    assert f["dialogue_scene_share"] == 0.75
    assert f["character_count"] == 4
    assert f["top_speech_share"] == pytest.approx(3 / 8)  # ANNA and BOB tie at 3; ANNA wins by name
    assert f["top3_speech_share"] == pytest.approx(7 / 8)
    assert f["graph_density"] == pytest.approx(4 / 6)  # ANNA-BOB, ANNA-CARL, ANNA-DAN, CARL-DAN


def test_keys_follow_feature_names_and_are_floats():
    f = script_features(film())
    assert tuple(f) == FEATURE_NAMES and len(FEATURE_NAMES) == 15
    assert all(type(v) is float for v in f.values())


def test_voice_variants_are_merged_first():
    f = script_features([scene(1, "INT. A", 5, ANNA=1), scene(2, "INT. B", 5, **{"ANNA'S VOICE": 1})])
    assert f["character_count"] == 1 and f["top_speech_share"] == 1.0


def test_film_without_dialogue_gives_zeros_not_nan():
    f = script_features([scene(1, "INT. A", 0), scene(2, "EXT. B", 0)])
    assert not any(math.isnan(v) for v in f.values())
    for name in ["speeches_per_scene", "dialogue_scene_share", "character_count", "top_speech_share",
                 "top3_speech_share", "graph_density", "scene_words_cv", "mean_scene_words"]:
        assert f[name] == 0.0


def test_no_headed_scenes_raises():
    with pytest.raises(ValueError, match="no headed scenes"):
        script_features([Scene(index=0, heading="", text="front matter")])
