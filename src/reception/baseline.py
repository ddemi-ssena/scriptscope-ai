"""Secondary reception-tier baseline: XGBoost on script features, explained with TreeSHAP (Feature 5).

The tier is the tertile of TMDB vote_average (audience rating) with cut points
from the train split only. It is not a box-office prediction. SHAP values come
from XGBoost's built-in TreeSHAP (`pred_contribs=True`).

Usage: python -m src.reception.baseline {train,predict <imdb_id>}
"""
import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from src.analysis.scene_tagger import MOVIES_FILE
from src.parser.moviesum_xml import parse_moviesum_xml
from src.reception.features import FEATURE_NAMES, script_features
from src.schemas.reception import ReceptionPrediction, ShapContribution, Tier
from src.schemas.screenplay import Scene

CLASSES: tuple[Tier, ...] = ("low", "medium", "high")
RECEPTION_DIR = Path("data/processed/reception")
SEED = 0
ROUNDS = 200
PARAMS = {"objective": "multi:softprob", "num_class": len(CLASSES), "max_depth": 3, "eta": 0.05}
TOP_FEATURES = 5
FIXED_CAVEATS = (
    "Secondary baseline: estimates the TMDB audience-rating tier (vote_average tertiles), not box office.",
    "Trained on about 1.2k MovieSum films with TMDB matches, mostly English-language studio releases.",
    "Uses script structure features only; it cannot judge the quality of the writing.",
)
TRAINING_CAVEAT = "This film was in the training data, so the estimate is optimistic."
COMMAND = "python -m src.reception.baseline"


def tier_cuts(values: Sequence[float]) -> tuple[float, float]:
    low, high = np.quantile(np.asarray(values, dtype=float), [1 / 3, 2 / 3])
    return float(low), float(high)


def assign_tier(value: float, cuts: tuple[float, float]) -> Tier:
    if value < cuts[0]:
        return "low"
    if value < cuts[1]:
        return "medium"
    return "high"


def confusion(pairs: Sequence[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """Rows are the true tier, columns the predicted tier."""
    table = {true: {pred: 0 for pred in CLASSES} for true in CLASSES}
    for true, pred in pairs:
        table[true][pred] += 1
    return table


def macro_f1(pairs: Sequence[tuple[str, str]]) -> float:
    """Mean F1 over the three tiers; a tier with no true or predicted examples scores 0."""
    scores = []
    for tier in CLASSES:
        tp = sum(t == tier and p == tier for t, p in pairs)
        fp = sum(t != tier and p == tier for t, p in pairs)
        fn = sum(t == tier and p != tier for t, p in pairs)
        scores.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return sum(scores) / len(scores)


def evaluate(pairs: Sequence[tuple[str, str]], majority: str) -> dict:
    if not pairs:
        raise ValueError("Nothing to evaluate.")
    return {
        "n": len(pairs),
        "accuracy": sum(t == p for t, p in pairs) / len(pairs),
        "macro_f1": macro_f1(pairs),
        "majority_baseline": sum(t == majority for t, _ in pairs) / len(pairs),
        "confusion": confusion(pairs),
    }


def train_model(features: np.ndarray, labels: Sequence[int], seed: int = SEED,
                feature_names: Sequence[str] = FEATURE_NAMES) -> xgb.Booster:
    data = xgb.DMatrix(features, label=np.asarray(labels), feature_names=list(feature_names))
    return xgb.train({**PARAMS, "seed": seed}, data, num_boost_round=ROUNDS)


def predict_proba(booster: xgb.Booster, features: np.ndarray) -> np.ndarray:
    return booster.predict(xgb.DMatrix(features, feature_names=booster.feature_names))


def shap_values(booster: xgb.Booster, features: np.ndarray) -> np.ndarray:
    """Shape (rows, classes, features + 1); the last column is the bias."""
    return booster.predict(xgb.DMatrix(features, feature_names=booster.feature_names), pred_contribs=True)


def predict_scenes(scenes: list[Scene], booster: xgb.Booster, meta: dict,
                   in_training: bool = False) -> ReceptionPrediction:
    """Score one screenplay; needs no TMDB data."""
    row = np.array([list(script_features(scenes).values())])
    probabilities = predict_proba(booster, row)[0]
    best = int(np.argmax(probabilities))
    contributions = shap_values(booster, row)[0, best, :-1]
    names = list(meta["feature_names"])
    order = sorted(range(len(names)), key=lambda i: (-abs(contributions[i]), names[i]))[:TOP_FEATURES]
    test = meta["metrics"]["test"]
    caveats = [
        *FIXED_CAVEATS,
        f"Test accuracy {test['accuracy']:.0%} vs {test['majority_baseline']:.0%} for always guessing "
        f"the most common tier (n={test['n']}).",
    ]
    if in_training:
        caveats.append(TRAINING_CAVEAT)
    return ReceptionPrediction(
        tier=CLASSES[best],
        probabilities={tier: float(p) for tier, p in zip(CLASSES, probabilities)},
        shap_top_features=[ShapContribution(feature=names[i], contribution=float(contributions[i]))
                           for i in order],
        caveats=caveats,
    )


def _load_movies() -> pd.DataFrame:
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    return pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "split", "script", "vote_average"])


def build_table(movies: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """One feature row per film; invalid XML or no headed scenes -> skipped and returned, never dropped."""
    rows, skipped = [], []
    for film in movies.itertuples(index=False):
        try:
            scenes, _ = parse_moviesum_xml(film.script)
            features = script_features(scenes)
        except ValueError:
            skipped.append(film.imdb_id)
            continue
        rows.append({"imdb_id": film.imdb_id, "split": film.split,
                     "vote_average": film.vote_average, **features})
    return pd.DataFrame(rows), skipped


def _table_lines(title: str, result: dict) -> list[str]:
    lines = [
        f"## {title} (n={result['n']})", "",
        f"- Accuracy: {result['accuracy']:.3f}",
        f"- Macro-F1: {result['macro_f1']:.3f}",
        f"- Majority-tier baseline accuracy: {result['majority_baseline']:.3f}", "",
        "| true \\ predicted | " + " | ".join(CLASSES) + " |",
        "|---" * (len(CLASSES) + 1) + "|",
    ]
    lines += [f"| {true} | " + " | ".join(str(row[p]) for p in CLASSES) + " |"
              for true, row in result["confusion"].items()]
    return lines + [""]


def build_report(meta: dict, importance: dict[str, float]) -> str:
    cuts = meta["cuts"]
    lines = [
        "# Reception baseline report", "",
        "Secondary baseline: XGBoost on script structure features, predicting the tertile of "
        "TMDB vote_average (audience rating). Not a box-office prediction.", "",
        f"- Tier cut points (train split): low < {cuts[0]:.3f} <= medium < {cuts[1]:.3f} <= high",
        f"- Films: {meta['counts']}",
        f"- Skipped (invalid XML or no headed scenes): {meta['skipped']}",
        f"- Majority tier in train: {meta['majority']}",
        f"- Model: {ROUNDS} rounds, max_depth {PARAMS['max_depth']}, eta {PARAMS['eta']}, seed {meta['seed']}", "",
    ]
    lines += _table_lines("Validation", meta["metrics"]["validation"])
    lines += _table_lines("Test", meta["metrics"]["test"])
    lines += ["## Global importance (test split)", "",
              "Mean |SHAP| toward each film's predicted tier, in raw margin units.", "",
              "| feature | mean abs SHAP |", "|---|---|"]
    lines += [f"| {name} | {value:.4f} |" for name, value in
              sorted(importance.items(), key=lambda item: -item[1])]
    return "\n".join(lines) + "\n"


def cmd_train() -> None:
    started = time.perf_counter()
    table, skipped = build_table(_load_movies())
    names = list(FEATURE_NAMES)
    train = table[table["split"] == "train"]
    cuts = tier_cuts(train["vote_average"])
    tiers = table["vote_average"].map(lambda v: assign_tier(v, cuts))
    majority = tiers[train.index].value_counts().sort_index().idxmax()
    booster = train_model(train[names].to_numpy(), [CLASSES.index(t) for t in tiers[train.index]])

    metrics, importance = {}, {}
    for split in ("validation", "test"):
        part = table[table["split"] == split]
        predicted = predict_proba(booster, part[names].to_numpy()).argmax(axis=1)
        metrics[split] = evaluate(list(zip(tiers[part.index], (CLASSES[i] for i in predicted))), majority)
        if split == "test":
            contribs = shap_values(booster, part[names].to_numpy())[np.arange(len(part)), predicted, :-1]
            importance = {name: float(v) for name, v in zip(names, np.abs(contribs).mean(axis=0))}

    meta = {
        "feature_names": names, "classes": list(CLASSES), "cuts": list(cuts), "seed": SEED,
        "majority": majority, "counts": table["split"].value_counts().to_dict(),
        "skipped": len(skipped), "skipped_ids": skipped, "metrics": metrics,
    }
    RECEPTION_DIR.mkdir(parents=True, exist_ok=True)
    booster.save_model(RECEPTION_DIR / "model.json")
    (RECEPTION_DIR / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (RECEPTION_DIR / "report.md").write_text(build_report(meta, importance), encoding="utf-8", newline="\n")
    test, val = metrics["test"], metrics["validation"]
    print(f"Trained on {len(train)} films in {time.perf_counter() - started:.0f}s; skipped {len(skipped)}.")
    print(f"Validation accuracy {val['accuracy']:.3f} (majority {val['majority_baseline']:.3f}); "
          f"test accuracy {test['accuracy']:.3f} (majority {test['majority_baseline']:.3f}).")
    print(f"Wrote {RECEPTION_DIR / 'model.json'}, meta.json and report.md")


def load_model() -> tuple[xgb.Booster, dict]:
    model_path = RECEPTION_DIR / "model.json"
    if not model_path.exists():
        raise FileNotFoundError(f"{model_path} not found. Run `{COMMAND} train` first.")
    booster = xgb.Booster()
    booster.load_model(model_path)
    meta = json.loads((RECEPTION_DIR / "meta.json").read_text(encoding="utf-8"))
    return booster, meta


def cmd_predict(imdb_id: str) -> None:
    booster, meta = load_model()
    movies = _load_movies()
    film = movies[movies["imdb_id"] == imdb_id]
    if film.empty:
        raise ValueError(f"No film with imdb_id {imdb_id!r} in {MOVIES_FILE}.")
    scenes, _ = parse_moviesum_xml(film.iloc[0]["script"])
    prediction = predict_scenes(scenes, booster, meta, in_training=film.iloc[0]["split"] == "train")
    output = RECEPTION_DIR / "predictions" / f"{imdb_id}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(prediction.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"{film.iloc[0]['title']} ({imdb_id}): tier {prediction.tier}")
    print("  probabilities: " + ", ".join(f"{t} {p:.2f}" for t, p in prediction.probabilities.items()))
    for item in prediction.shap_top_features:
        print(f"  {item.feature}: {item.contribution:+.3f}")
    print(f"Wrote {output}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog=COMMAND, description="Secondary reception-tier baseline (no API calls).")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("train", help="build script features, train, and write model.json, meta.json, report.md")
    predict = commands.add_parser("predict", help="estimate one film's tier with SHAP explanations")
    predict.add_argument("imdb_id", help="film to score, e.g. tt0134273")
    args = parser.parse_args(argv)
    if args.command == "train":
        cmd_train()
    else:
        cmd_predict(args.imdb_id)


if __name__ == "__main__":
    main()
