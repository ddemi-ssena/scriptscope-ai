import pytest

from src.analysis.character_graph import build_graph, graph_metrics
from src.analysis.curves import build_curves
from src.report.facts import character_summary, emotion_summary, pacing_summary
from src.schemas.screenplay import Scene, SceneAnalysis


def scene(index, words, heading="INT. A - DAY", **counts):
    return Scene(index=index, heading=heading, text=" ".join(["w"] * words),
                 characters=list(counts), speech_counts=counts)


def tag(index, emotion, intensity=1.0, function="setup"):
    return SceneAnalysis(scene_index=index, emotion=emotion, intensity=intensity, narrative_function=function)


def test_pacing_summary_drops_front_matter_and_orders_longest():
    scenes = [Scene(index=0, heading="", text="TITLE"), scene(1, 10), scene(2, 600), scene(3, 40), scene(4, 600)]
    pacing = pacing_summary(scenes)
    assert pacing.scene_count == 4 and pacing.total_words == 1250
    assert pacing.median_scene_words == 320.0
    assert pacing.short_scene_share == 0.5 and pacing.long_scene_share == 0.5
    assert [s.index for s in pacing.longest] == [2, 4, 3]


def test_pacing_summary_without_headed_scenes_raises():
    with pytest.raises(ValueError, match="no headed scenes"):
        pacing_summary([Scene(index=0, heading="", text="front matter")])


def test_emotion_summary_counts_and_thirds():
    scenes = [scene(i, 5) for i in range(1, 8)]
    analyses = {1: tag(1, "joy", 0.5), 2: tag(2, "joy", 1.0, "conflict"), 4: tag(4, "fear", 0.5),
                5: tag(5, "neutral"), 6: tag(6, "sadness", 1.0, "resolution"), 7: tag(7, "anger", 0.5)}
    summary = emotion_summary(build_curves(scenes, analyses), analyses)
    assert summary.tagged == 6 and summary.total == 7
    assert summary.emotions == {"joy": 2, "fear": 1, "neutral": 1, "sadness": 1, "anger": 1}
    assert summary.narrative_functions == {"setup": 4, "conflict": 1, "resolution": 1}
    assert summary.valence_thirds == [0.75, -0.25, -0.75]


def test_emotion_summary_with_no_tags():
    scenes = [scene(1, 5), scene(2, 5)]
    summary = emotion_summary(build_curves(scenes, {}), {})
    assert summary.tagged == 0 and summary.emotions == {} and summary.valence_thirds == []


def test_character_summary_top_five_and_none():
    scenes = [scene(1, 5, A=6, B=5, C=4), scene(2, 5, D=3, E=2, F=1, A=1)]
    graph = graph_metrics(build_graph(scenes), scenes, "tt1", "T", {})
    summary = character_summary(graph)
    assert [c.name for c in summary.top] == ["A", "B", "C", "D", "E"]
    assert summary.metrics.character_count == 6
    empty = [scene(1, 5)]
    assert character_summary(graph_metrics(build_graph(empty), empty, "tt1", "T", {})) is None
