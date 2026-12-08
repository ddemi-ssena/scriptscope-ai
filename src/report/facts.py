"""Pure summaries of already-computed tool results for the coverage report (Feature 7).

Nothing here reads files or calls a model.
"""
import statistics
from collections import Counter

from src.analysis.curves import FilmCurves
from src.reception.features import LONG_SCENE_WORDS, SHORT_SCENE_WORDS
from src.schemas.character_graph import CharacterGraph
from src.schemas.coverage import CharacterSummary, EmotionSummary, PacingSummary, SceneLength
from src.schemas.screenplay import Scene, SceneAnalysis

LONGEST_SCENES = 3
TOP_CHARACTERS = 5


def pacing_summary(scenes: list[Scene]) -> PacingSummary:
    """Scene lengths of the headed scenes; leading front matter is dropped."""
    headed = [scene for scene in scenes if scene.heading]
    if not headed:
        raise ValueError("The script has no headed scenes.")
    lengths = [SceneLength(index=s.index, heading=s.heading, words=len(s.text.split())) for s in headed]
    words = [length.words for length in lengths]
    return PacingSummary(
        scene_count=len(lengths),
        total_words=sum(words),
        median_scene_words=float(statistics.median(words)),
        short_scene_share=sum(w < SHORT_SCENE_WORDS for w in words) / len(words),
        long_scene_share=sum(w > LONG_SCENE_WORDS for w in words) / len(words),
        longest=sorted(lengths, key=lambda length: (-length.words, length.index))[:LONGEST_SCENES],
    )


def _thirds(values: list[float]) -> list[float]:
    if len(values) < 3:
        return []
    size = len(values)
    bounds = [0, round(size / 3), round(2 * size / 3), size]
    return [statistics.fmean(values[bounds[i]:bounds[i + 1]]) for i in range(3)]


def emotion_summary(curves: FilmCurves, analyses: dict[int, SceneAnalysis]) -> EmotionSummary:
    """Counts over tagged scenes; valence thirds split by position among the tagged scenes."""
    tagged = [analyses[index] for index in curves.scene_indexes if index in analyses]
    valences = [v for v in curves.valences if v is not None]
    return EmotionSummary(
        tagged=len(tagged),
        total=len(curves.scene_indexes),
        emotions=dict(Counter(tag.emotion for tag in tagged).most_common()),
        narrative_functions=dict(Counter(tag.narrative_function for tag in tagged).most_common()),
        valence_thirds=_thirds(valences),
    )


def character_summary(graph: CharacterGraph) -> CharacterSummary | None:
    """None when the script has no speaking characters."""
    if not graph.characters:
        return None
    return CharacterSummary(metrics=graph.film, top=graph.characters[:TOP_CHARACTERS])
