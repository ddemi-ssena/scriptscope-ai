"""Per-scene emotion and pacing curves for one film (Feature 3c).

Pacing is each scene's length in words (shorter scenes read faster). Emotion
comes from the 3a tags in data/processed/scene_analysis/<imdb_id>.jsonl, which
may cover only some scenes. Valence is our own simplification, not a GoEmotions
rule: joy counts as +intensity, anger/fear/sadness/disgust as -intensity, and
surprise/neutral as 0.

Usage: python -m src.analysis.curves <imdb_id>
"""
import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

import pandas as pd
from matplotlib.figure import Figure
from pydantic import ValidationError

from src.analysis.scene_tagger import MOVIES_FILE, OUTPUT_DIR as TAGS_DIR
from src.parser.moviesum_xml import parse_moviesum_xml
from src.schemas.screenplay import Emotion, NarrativeFunction, Scene, SceneAnalysis

CURVES_DIR = Path("data/processed/curves")
VALENCE_SIGN: dict[Emotion, int] = {
    "anger": -1, "disgust": -1, "fear": -1, "joy": 1,
    "sadness": -1, "surprise": 0, "neutral": 0,
}
# Colors from the dataviz reference palette: one series color, gray inks.
SERIES_COLOR = "#257de0"
INK = "#191919"
SECONDARY_INK = "#666666"
GRID = "#e7e7e7"


@dataclass
class FilmCurves:
    """Per-scene values lined up by position; untagged scenes hold None."""

    scene_indexes: list[int]
    words: list[int]
    emotions: list[Emotion | None]
    intensities: list[float | None]
    valences: list[float | None]
    functions: list[NarrativeFunction | None]

    @property
    def tagged_count(self) -> int:
        return sum(emotion is not None for emotion in self.emotions)


def read_analyses(path: Path, scene_indexes: set[int]) -> dict[int, SceneAnalysis]:
    """Read 3a tags for one film; a missing file means nothing is tagged yet."""
    if not path.exists():
        return {}
    # Split on "\n" only: splitlines() also breaks on U+2028/U+2029/U+0085.
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    analyses: dict[int, SceneAnalysis] = {}
    for number, line in enumerate(lines, start=1):
        try:
            analysis = SceneAnalysis.model_validate_json(line)
        except ValidationError as error:
            raise ValueError(f"{path}:{number}: invalid SceneAnalysis: {error}") from error
        index = analysis.scene_index
        if index in analyses:
            raise ValueError(f"{path}:{number}: duplicate scene_index {index}")
        if index not in scene_indexes:
            raise ValueError(f"{path}:{number}: scene_index {index} is not a headed scene of this film")
        analyses[index] = analysis
    return analyses


def headed_scenes(scenes: list[Scene]) -> list[Scene]:
    """Scenes with a heading; leading front matter (heading "") is dropped, as the tagger does."""
    headed = [scene for scene in scenes if scene.heading]
    if not headed:
        raise ValueError("The film has no headed scenes to plot.")
    return headed


def build_curves(scenes: list[Scene], analyses: dict[int, SceneAnalysis]) -> FilmCurves:
    headed = headed_scenes(scenes)
    tags = [analyses.get(scene.index) for scene in headed]
    return FilmCurves(
        scene_indexes=[scene.index for scene in headed],
        words=[len(scene.text.split()) for scene in headed],
        emotions=[tag.emotion if tag else None for tag in tags],
        intensities=[tag.intensity if tag else None for tag in tags],
        valences=[VALENCE_SIGN[tag.emotion] * tag.intensity if tag else None for tag in tags],
        functions=[tag.narrative_function if tag else None for tag in tags],
    )


def _style(axes, ylabel: str) -> None:
    axes.set_ylabel(ylabel, color=SECONDARY_INK)
    axes.tick_params(colors=SECONDARY_INK)
    axes.grid(axis="y", color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(GRID)


def draw_curves(curves: FilmCurves, title: str, path: Path) -> None:
    """Draw pacing, the emotion strip, and valence as one PNG."""
    figure = Figure(figsize=(12, 9), layout="constrained")
    pacing, strip, valence = figure.subplots(3, 1, sharex=True, height_ratios=[1, 1.4, 1])
    x = curves.scene_indexes
    total = len(x)
    figure.suptitle(f"{title} - {curves.tagged_count} of {total} scenes tagged", color=INK)

    pacing.bar(x, curves.words, color=SERIES_COLOR, width=0.8)
    _style(pacing, "Words per scene")
    pacing.set_title("Pacing (shorter scenes read faster)", color=INK, loc="left")

    emotions = list(get_args(Emotion))
    tagged = [(i, e, s) for i, e, s in zip(x, curves.emotions, curves.intensities) if e is not None]
    if tagged:
        strip.scatter(
            [i for i, _, _ in tagged], [emotions.index(e) for _, e, _ in tagged],
            s=[20 + 180 * s for _, _, s in tagged], color=SERIES_COLOR,
            edgecolors="white", linewidths=1, zorder=3,
        )
    strip.set_yticks(range(len(emotions)), emotions)
    strip.set_ylim(len(emotions) - 0.5, -0.5)  # first emotion on top
    _style(strip, "Emotion")
    strip.set_title("Emotion (dot size = intensity)", color=INK, loc="left")

    # NaN for untagged scenes breaks the line instead of joining across gaps.
    values = [float("nan") if v is None else v for v in curves.valences]
    valence.axhline(0, color=SECONDARY_INK, linewidth=0.8)
    valence.plot(x, values, color=SERIES_COLOR, linewidth=2, marker="o", markersize=5)
    valence.set_ylim(-1.05, 1.05)
    _style(valence, "Valence")
    valence.set_title("Valence (joy +, anger/fear/sadness/disgust -, surprise/neutral 0)",
                      color=INK, loc="left")
    valence.set_xlabel("Scene", color=SECONDARY_INK)

    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=100, facecolor="white")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m src.analysis.curves",
        description="Plot per-scene pacing, emotion and valence for one film (no API calls).",
    )
    parser.add_argument("imdb_id", help="film to plot, e.g. tt0134273")
    args = parser.parse_args(argv)

    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    movies = pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "script"])
    film = movies[movies["imdb_id"] == args.imdb_id]
    if film.empty:
        raise ValueError(f"No film with imdb_id {args.imdb_id!r} in {MOVIES_FILE}.")
    scenes, _ = parse_moviesum_xml(film.iloc[0]["script"])
    headed = headed_scenes(scenes)
    analyses = read_analyses(TAGS_DIR / f"{args.imdb_id}.jsonl", {scene.index for scene in headed})
    curves = build_curves(headed, analyses)

    output = CURVES_DIR / f"{args.imdb_id}.png"
    draw_curves(curves, f"{film.iloc[0]['title']} ({args.imdb_id})", output)
    print(f"Wrote {output}: tagged {curves.tagged_count} of {len(curves.scene_indexes)} scenes")


if __name__ == "__main__":
    main()
