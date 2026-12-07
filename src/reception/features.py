"""Script-only features for the reception baseline (Feature 5).

Everything here comes from the parsed screenplay, never from TMDB metadata, so
the same features can be computed for an uploaded draft.
"""
import statistics

from src.analysis.character_graph import build_graph, graph_metrics, merge_voice_variants
from src.schemas.screenplay import Scene

SHORT_SCENE_WORDS = 50
LONG_SCENE_WORDS = 500
FEATURE_NAMES = (
    "scene_count",
    "total_words",
    "mean_scene_words",
    "median_scene_words",
    "scene_words_cv",
    "short_scene_share",
    "long_scene_share",
    "int_share",
    "night_share",
    "speeches_per_scene",
    "dialogue_scene_share",
    "character_count",
    "top_speech_share",
    "top3_speech_share",
    "graph_density",
)


def script_features(scenes: list[Scene]) -> dict[str, float]:
    """The 15 features in FEATURE_NAMES order; leading front matter (heading "") is dropped."""
    headed = [scene for scene in scenes if scene.heading]
    if not headed:
        raise ValueError("The script has no headed scenes to compute features from.")
    words = [len(scene.text.split()) for scene in headed]
    count = len(headed)
    mean = statistics.fmean(words)
    merged, aliases = merge_voice_variants(headed)
    graph = build_graph(merged)
    metrics = graph_metrics(graph, merged, "", "", aliases)
    speeches = metrics.film.total_speeches
    top3 = sum(c.speeches for c in metrics.characters[:3])
    headings = [scene.heading.upper() for scene in headed]
    values = {
        "scene_count": count,
        "total_words": sum(words),
        "mean_scene_words": mean,
        "median_scene_words": statistics.median(words),
        "scene_words_cv": statistics.pstdev(words) / mean if mean else 0.0,
        "short_scene_share": sum(w < SHORT_SCENE_WORDS for w in words) / count,
        "long_scene_share": sum(w > LONG_SCENE_WORDS for w in words) / count,
        "int_share": sum(h.startswith("INT") for h in headings) / count,
        "night_share": sum("NIGHT" in h for h in headings) / count,
        "speeches_per_scene": speeches / count,
        "dialogue_scene_share": metrics.film.scenes_with_dialogue / count,
        "character_count": metrics.film.character_count,
        "top_speech_share": metrics.film.top_speech_share,
        "top3_speech_share": top3 / speeches if speeches else 0.0,
        "graph_density": metrics.film.density,
    }
    return {name: float(values[name]) for name in FEATURE_NAMES}
