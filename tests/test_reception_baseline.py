import numpy as np
import pandas as pd
import pytest

from src.reception import baseline
from src.reception.baseline import (
    CLASSES,
    FIXED_CAVEATS,
    TRAINING_CAVEAT,
    assign_tier,
    build_report,
    evaluate,
    macro_f1,
    predict_proba,
    predict_scenes,
    shap_values,
    tier_cuts,
    train_model,
)
from src.reception.features import FEATURE_NAMES
from src.schemas.reception import ReceptionPrediction
from src.schemas.screenplay import Scene


def synthetic(n=30, seed=1):
    """Rows whose first feature drives the tier, so a tiny model can learn it."""
    rng = np.random.default_rng(seed)
    features = rng.normal(size=(n, len(FEATURE_NAMES)))
    labels = [0 if x < -0.4 else 1 if x < 0.4 else 2 for x in features[:, 0]]
    return features, labels


def meta(accuracy=0.4, majority=0.33):
    return {
        "feature_names": list(FEATURE_NAMES),
        "metrics": {"test": {"accuracy": accuracy, "majority_baseline": majority, "n": 148}},
    }


def scenes():
    return [
        Scene(index=1, heading="INT. A - DAY", text="one two three", characters=["ANNA", "BOB"],
              speech_counts={"ANNA": 2, "BOB": 1}),
        Scene(index=2, heading="EXT. B - NIGHT", text="four five", characters=["ANNA"],
              speech_counts={"ANNA": 1}),
    ]


@pytest.mark.parametrize(
    "value, tier",
    [(6.0, "low"), (6.66, "medium"), (7.0, "medium"), (7.31, "high"), (9.0, "high")],
)
def test_assign_tier_boundaries(value, tier):
    assert assign_tier(value, (6.66, 7.31)) == tier


def test_tier_cuts_are_tertiles():
    assert tier_cuts([1, 2, 3, 4, 5, 6, 7]) == pytest.approx((3.0, 5.0))


def test_macro_f1_hand_computed():
    pairs = [("low", "low"), ("low", "medium"), ("medium", "medium"), ("high", "medium")]
    # low: tp1 fp0 fn1 -> 2/3; medium: tp1 fp2 fn0 -> 2/4; high: tp0 -> 0
    assert macro_f1(pairs) == pytest.approx((2 / 3 + 0.5 + 0) / 3)


def test_evaluate_reports_majority_baseline_and_confusion():
    pairs = [("low", "low"), ("medium", "low"), ("medium", "medium"), ("high", "high")]
    result = evaluate(pairs, majority="medium")
    assert result["accuracy"] == 0.75 and result["majority_baseline"] == 0.5 and result["n"] == 4
    assert result["confusion"]["medium"] == {"low": 1, "medium": 1, "high": 0}


def test_evaluate_rejects_empty():
    with pytest.raises(ValueError):
        evaluate([], majority="low")


def test_training_is_deterministic_and_probabilities_sum_to_one():
    features, labels = synthetic()
    first = predict_proba(train_model(features, labels), features)
    second = predict_proba(train_model(features, labels), features)
    assert np.array_equal(first, second)
    assert np.allclose(first.sum(axis=1), 1.0)


def test_shap_contributions_add_up_to_the_raw_margin():
    features, labels = synthetic()
    booster = train_model(features, labels)
    contribs = shap_values(booster, features)
    import xgboost as xgb

    margins = booster.predict(xgb.DMatrix(features, feature_names=booster.feature_names), output_margin=True)
    assert contribs.shape == (len(features), len(CLASSES), len(FEATURE_NAMES) + 1)
    assert np.allclose(contribs.sum(axis=2), margins, atol=1e-4)


@pytest.mark.parametrize("in_training", [False, True])
def test_predict_scenes(in_training):
    features, labels = synthetic()
    prediction = predict_scenes(scenes(), train_model(features, labels), meta(), in_training=in_training)
    assert prediction.tier in CLASSES
    assert set(prediction.probabilities) == set(CLASSES)
    assert sum(prediction.probabilities.values()) == pytest.approx(1.0)
    top = [abs(item.contribution) for item in prediction.shap_top_features]
    assert len(top) == 5 and top == sorted(top, reverse=True)
    assert prediction.caveats[:3] == list(FIXED_CAVEATS)
    assert "Test accuracy 40% vs 33%" in prediction.caveats[3]
    assert (TRAINING_CAVEAT in prediction.caveats) is in_training
    assert ReceptionPrediction.model_validate_json(prediction.model_dump_json()) == prediction


def test_report_lists_baseline_and_importance():
    result = evaluate([("low", "low"), ("high", "low")], majority="low")
    report = build_report(
        {"cuts": [6.6, 7.3], "counts": {"train": 2}, "skipped": 0, "majority": "low", "seed": 0,
         "metrics": {"validation": result, "test": result}},
        {"scene_count": 0.2, "total_words": 0.5},
    )
    assert "Majority-tier baseline accuracy: 0.500" in report
    assert report.index("| total_words |") < report.index("| scene_count |")
    assert "not a box-office prediction" in report.lower()


def xml_script(speakers):
    lines = "".join(f"<character>{name}</character><dialogue>Line.</dialogue>" for name in speakers)
    return f"<script><scene><stage_direction>INT. A - DAY</stage_direction>{lines}</scene></script>"


@pytest.fixture
def film_data(tmp_path, monkeypatch):
    rows = []
    rng = np.random.default_rng(3)
    for i in range(36):
        split = "train" if i < 24 else "validation" if i < 30 else "test"
        speakers = ["ANNA"] * (1 + i % 5) + ["BOB"] * (i % 3)
        rows.append({"imdb_id": f"tt{i}", "title": f"Film {i}", "split": split,
                     "script": xml_script(speakers), "vote_average": float(rng.uniform(5, 8))})
    rows.append({"imdb_id": "ttbad", "title": "Broken", "split": "train", "script": "not xml",
                 "vote_average": 6.0})
    movies = tmp_path / "movies.parquet"
    pd.DataFrame(rows).to_parquet(movies)
    monkeypatch.setattr(baseline, "MOVIES_FILE", movies)
    monkeypatch.setattr(baseline, "RECEPTION_DIR", tmp_path / "reception")
    return tmp_path / "reception"


def test_train_then_predict(film_data, capsys):
    baseline.main(["train"])
    for name in ["model.json", "meta.json", "report.md"]:
        assert (film_data / name).exists()
    assert "Skipped (invalid XML or no headed scenes): 1" in (film_data / "report.md").read_text(encoding="utf-8")
    baseline.main(["predict", "tt0"])
    prediction = ReceptionPrediction.model_validate_json(
        (film_data / "predictions" / "tt0.json").read_text(encoding="utf-8"))
    assert TRAINING_CAVEAT in prediction.caveats
    baseline.main(["predict", "tt35"])  # a test-split film
    prediction = ReceptionPrediction.model_validate_json(
        (film_data / "predictions" / "tt35.json").read_text(encoding="utf-8"))
    assert TRAINING_CAVEAT not in prediction.caveats
    assert "tier" in capsys.readouterr().out


def test_predict_without_model_raises(film_data):
    with pytest.raises(FileNotFoundError, match="train` first"):
        baseline.main(["predict", "tt0"])


def test_predict_unknown_film_raises(film_data):
    baseline.main(["train"])
    with pytest.raises(ValueError, match="No film with imdb_id 'tt404'"):
        baseline.main(["predict", "tt404"])


def test_missing_dataset_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(baseline, "MOVIES_FILE", tmp_path / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        baseline.main(["train"])
