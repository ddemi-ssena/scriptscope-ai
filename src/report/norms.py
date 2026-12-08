"""Reference values from highly rated films, so a script's numbers can be read as low, typical or high.

"Highly rated" is the reception high tier: vote_average at or above the cut in
data/processed/reception/meta.json (the same films the RAG store indexes).
`build` computes the script features of each of those films once and saves
the sorted values; reports then place a script's numbers among them.

Usage: python -m src.report.norms build
"""
import argparse
import bisect
import json
from pathlib import Path

import pandas as pd

from src.analysis.scene_tagger import MOVIES_FILE
from src.parser.moviesum_xml import parse_moviesum_xml
from src.reception.features import script_features
from src.schemas.coverage import FeatureComparison

NORMS_FILE = Path("data/processed/reports/norms.json")
RECEPTION_META = Path("data/processed/reception/meta.json")
COMMAND = "python -m src.report.norms build"
LOW_BELOW = 20.0
HIGH_ABOVE = 80.0
# Numbers a plain-text script has; the rest need character cues.
STRUCTURE_FEATURES = ("scene_count", "median_scene_words", "short_scene_share", "long_scene_share",
                      "int_share", "night_share")
DIALOGUE_FEATURES = ("dialogue_scene_share", "speeches_per_scene", "character_count", "top_speech_share",
                     "graph_density")
SHARES = {"short_scene_share", "long_scene_share", "int_share", "night_share", "dialogue_scene_share",
          "top_speech_share"}
LABELS = {
    "scene_count": "scenes",
    "median_scene_words": "median scene words",
    "short_scene_share": "short scenes (under 50 words)",
    "long_scene_share": "long scenes (over 500 words)",
    "int_share": "interior scenes",
    "night_share": "night scenes",
    "dialogue_scene_share": "scenes with dialogue",
    "speeches_per_scene": "speeches per scene",
    "character_count": "speaking characters",
    "top_speech_share": "top speaker's share of speeches",
    "graph_density": "character network density",
}


def format_value(feature: str, value: float) -> str:
    if feature in SHARES:
        return f"{round(value * 100)}%"
    if feature == "graph_density":
        return f"{value:.2f}"
    if feature == "speeches_per_scene":
        return f"{value:.1f}"
    return f"{round(value):,}"


def percentile(values: list[float], x: float) -> float:
    """Mid-rank percentile of x among sorted values: share below plus half the share equal."""
    below = bisect.bisect_left(values, x)
    equal = bisect.bisect_right(values, x) - below
    return 100.0 * (below + equal / 2) / len(values)


def _quantile(values: list[float], q: float) -> float:
    return float(pd.Series(values).quantile(q))


def compare(features: dict[str, float], norms: dict, names: tuple[str, ...]) -> list[FeatureComparison]:
    result = []
    for name in names:
        values = norms["features"][name]
        rank = percentile(values, features[name])
        label = "low" if rank < LOW_BELOW else "high" if rank > HIGH_ABOVE else "typical"
        result.append(FeatureComparison(feature=name, value=features[name], percentile=rank,
                                        p25=_quantile(values, 0.25), p75=_quantile(values, 0.75), label=label))
    return result


def build_norms(movies: pd.DataFrame, high_cut: float) -> dict:
    """Sorted feature values over films at or above the cut; films without headed scenes are skipped."""
    rows, skipped = [], 0
    for script in movies.loc[movies["vote_average"] >= high_cut, "script"]:
        try:
            scenes, _ = parse_moviesum_xml(script)
            rows.append(script_features(scenes))
        except ValueError:  # invalid XML or no headed scenes
            skipped += 1
    if not rows:
        raise ValueError(f"No film at or above vote_average {high_cut} has a parseable script.")
    names = STRUCTURE_FEATURES + DIALOGUE_FEATURES
    return {"films": len(rows), "skipped": skipped, "vote_average_cut": high_cut,
            "features": {name: sorted(row[name] for row in rows) for name in names}}


def load_norms() -> dict | None:
    """The saved norms, or None when `build` has not run yet."""
    if not NORMS_FILE.exists():
        return None
    return json.loads(NORMS_FILE.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m src.report.norms",
                                     description="Reference values from highly rated films (no API calls).")
    parser.add_subparsers(dest="command", required=True).add_parser("build", help="compute and save norms.json")
    parser.parse_args(argv)
    if not RECEPTION_META.exists():
        raise FileNotFoundError(f"{RECEPTION_META} not found. Run `python -m src.reception.baseline train` first.")
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    high_cut = float(json.loads(RECEPTION_META.read_text(encoding="utf-8"))["cuts"][1])
    movies = pd.read_parquet(MOVIES_FILE, columns=["script", "vote_average"])
    norms = build_norms(movies, high_cut)
    NORMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    NORMS_FILE.write_text(json.dumps(norms) + "\n", encoding="utf-8")
    print(f"Wrote {NORMS_FILE}: {norms['films']} films with vote_average >= {high_cut:.3f}, "
          f"skipped {norms['skipped']}")


if __name__ == "__main__":
    main()
