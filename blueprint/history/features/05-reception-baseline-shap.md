# Feature: Reception baseline & SHAP

**From build-plan:** feature 5
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/reception-baseline-shap`

## Goal

Train a secondary, explainable XGBoost classifier that estimates a
screenplay's **audience-rating tier** (high/medium/low) from **script
features alone**. It returns a `ReceptionPrediction` with:
- class probabilities;
- the top SHAP feature contributions;
- explicit caveats.

The coverage report (feature 7) will include it as a clearly labeled
secondary estimate. It is never a box-office prediction.

## In scope

- **Tier label:** TMDB `vote_average`, split into tertiles.
  - Cut points are computed on the **train split only**, so test films don't
    leak into them.
  - `low` if `v < c1`, `medium` if `c1 <= v < c2`, and `high` if `v >= c2`.
  - The cut points are saved with the model.
- **Script features:** computed from the parsed screenplay only. No TMDB
  metadata is used, so the model can run on an uploaded draft later. The 15
  features, in a fixed order:
  - **Scenes and words:** `scene_count`, `total_words`, `mean_scene_words`,
    `median_scene_words`, `scene_words_cv` (standard deviation ÷ mean).
  - **Scene-length shares:** `short_scene_share` (< 50 words) and
    `long_scene_share` (> 500 words).
  - **Headings:** `int_share` (headings starting `INT`) and `night_share`
    (headings containing `NIGHT`).
  - **Dialogue:** `speeches_per_scene` and `dialogue_scene_share`.
  - **Character graph** (feature 4 functions, after the VOICE merge):
    `character_count`, `top_speech_share`, `top3_speech_share`,
    `graph_density`.
- **Split:** MovieSum's own `split` column: train 1,192, validation 138,
  test 148. Train on train. Report metrics on validation and test.
- **Model:** native `xgboost.train` with `objective="multi:softprob"`,
  `num_class=3`, fixed seed and small fixed parameters (`max_depth=3`,
  `eta=0.05`, 200 rounds). No hyperparameter search.
- **SHAP:** XGBoost's built-in TreeSHAP
  (`Booster.predict(..., pred_contribs=True)`). The `shap` package isn't
  used.
  - `shap_top_features`: the 5 features with the largest absolute
    contribution toward the predicted tier.
- **Evaluation report** (`report.md`):
  - for validation and test: accuracy, macro-F1, a 3×3 confusion table, and
    the majority-class baseline accuracy;
  - global importance: mean |SHAP| per feature on the test split.
- **The prediction:** `ReceptionPrediction` (`tier`, `probabilities`,
  `shap_top_features`, `caveats`) in a new `src/schemas/reception.py`. It
  always carries these caveats:
  1. It is a secondary baseline that estimates the TMDB audience-rating tier,
     not box office.
  2. It was trained on about 1.2k MovieSum films with TMDB matches, mostly
     English-language studio releases.
  3. It uses script structure features only and cannot judge the quality of
     the writing.
  4. The test accuracy, shown next to the majority-class baseline.
  5. For a film from the train split: "this film was in the training data,
     so the estimate is optimistic".
- **CLI:** `python -m src.reception.baseline {train,predict}`.
  - `train` builds features for all films, trains, and writes three files to
    `data/processed/reception/`:
    - `model.json` (the XGBoost native format);
    - `meta.json` (cut points, feature names, metrics);
    - `report.md`.

    Rerunning replaces them, since they're regenerable and deterministic.
  - `predict <imdb_id>` loads the model and writes
    `data/processed/reception/predictions/<imdb_id>.json`. It prints the
    tier, probabilities and top features.
- **A pure `predict_scenes(scenes, model, meta) -> ReceptionPrediction`,** so
  features 7 and 8 can score an uploaded script without TMDB data.
- Add `xgboost` to `requirements.txt` and install it. scikit-learn isn't
  needed: the metrics are computed in code.

## Out of scope

- **Other inputs:** TMDB metadata features (genres, budget, year, runtime),
  emotion tags (not tagged for every film), and box-office or ROI tiers.
- **Model tuning:** hyperparameter search, cross-validation, calibration,
  and class rebalancing.
- **The `shap` package and SHAP plots:** a PNG chart isn't needed; feature
  7 uses the values.
- **Later features:** uploads, plain-text scripts and the report (features
  7 and 8). `predict_scenes` is the seam they will use.

## Build loop

`workflow.stepReview` is `feature`. Build all steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Script features**
  - New `src/reception/__init__.py` and `src/reception/features.py`:
    - `FEATURE_NAMES` (the 15, in order);
    - `script_features(scenes: list[Scene]) -> dict[str, float]`, a pure
      function reusing `merge_voice_variants`, `build_graph` and
      `graph_metrics` from `src.analysis.character_graph`.
  - The leading headless scene is dropped, as in 3c.
  - A film with no headed scenes raises `ValueError`.
  - Values with no speeches or no characters are 0.0, never NaN.
  - Tests in `tests/test_reception_features.py`:
    - each feature on a small hand-made film;
    - the key order matches `FEATURE_NAMES`;
    - a film without dialogue gives zeros, not NaN;
    - a film with no headed scenes raises.

  *Done when:* those tests pass.

- [x] **Step 2 - Labels, training and evaluation**
  - Add `xgboost` to `requirements.txt` and install it.
  - In `src/reception/baseline.py`:
    - `tier_cuts(values) -> tuple[float, float]` (tertiles);
    - `assign_tier(value, cuts) -> Tier`;
    - `macro_f1(pairs)`;
    - `train_model(features, labels, seed) -> xgb.Booster`;
    - `evaluate(...)`, returning accuracy, macro-F1, the confusion table and
      the majority baseline.
  - `train` writes `model.json`, `meta.json` and `report.md`. A missing
    `movies.parquet` raises `FileNotFoundError` pointing to
    `src.data_prep.merge`. A film whose script fails to parse is skipped and
    counted in the report, never silently dropped.
  - Tests:
    - tier boundaries, including values exactly at a cut point;
    - tertiles from a known list;
    - macro-F1 on a hand-computed case;
    - training on a tiny synthetic dataset is deterministic (same
      probabilities twice);
    - the report contains the majority baseline.

  *Done when:*
  - the tests pass;
  - `python -m src.reception.baseline train` runs on the real data and
    writes the three files;
  - the report shows validation and test accuracy next to the majority
    baseline.

- [x] **Step 3 - SHAP explanations and predict**
  - Add `src/schemas/reception.py` with `ShapContribution(feature,
    contribution)` and `ReceptionPrediction`.
  - `predict_scenes(scenes, model, meta)`:
    - computes the features;
    - takes the probabilities;
    - takes the `pred_contribs` values for the predicted class and keeps the
      top 5 by absolute value;
    - adds the caveats.
  - `predict <imdb_id>`:
    - adds the train-split caveat when it applies;
    - raises `FileNotFoundError` telling you to run `train` first when
      `model.json` is missing;
    - raises `ValueError` for an unknown film.
  - `report.md` gains the global mean |SHAP| table for the test split.
  - Tests:
    - on a tiny trained model, SHAP contributions plus the bias sum to the
      raw margin of the predicted class (the TreeSHAP additivity check);
    - top features are sorted by absolute value;
    - the probabilities sum to 1;
    - the caveats are always present, and the train caveat appears only for
      train films;
    - a missing model raises;
    - the prediction JSON round-trips.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.reception.baseline predict tt0134273` writes the
    prediction JSON and prints a tier, probabilities and 5 contributions.

## Files / areas

- **New:**
  - `src/reception/__init__.py`, `src/reception/features.py` and
    `src/reception/baseline.py`;
  - `src/schemas/reception.py`;
  - `tests/test_reception_features.py` and `tests/test_reception_baseline.py`.
- **Changed:** `requirements.txt` (`xgboost`).
- **Reused, unchanged:**
  - `src.analysis.character_graph` (merge, graph, metrics);
  - `src.parser.moviesum_xml.parse_moviesum_xml`;
  - `MOVIES_FILE`.

## Data / contracts

- **Inputs:** `data/processed/movies.parquet`, columns `imdb_id`, `title`,
  `split`, `script` and `vote_average`.
- **Outputs** in `data/processed/reception/` (gitignored and regenerable):
  - `model.json`;
  - `meta.json`: `feature_names`, `cuts`, `classes` (`["low", "medium",
    "high"]`), `seed`, per-split metrics, majority baselines, and the
    skipped-film count;
  - `report.md`;
  - `predictions/<imdb_id>.json`.
- **`ReceptionPrediction`:**
  - `tier`: `"high" | "medium" | "low"`;
  - `probabilities`: `dict[str, float]`, summing to 1;
  - `shap_top_features`: `list[ShapContribution]`, 5 items, each a feature
    name and a signed float;
  - `caveats`: `list[str]`.
- **Determinism:** same data and seed give the same model and metrics.

## Testing

- `python -m pytest`, using hand-made scenes and tiny synthetic feature
  tables with `tmp_path`.
- No real dataset in unit tests. Training tests use about 30 synthetic rows,
  so they stay fast.
- The real `train` and `predict` runs are the Try It Now. Their metrics are
  reported as observed, not asserted.

## Notes for the AI

- **Expect weak accuracy.** Report it honestly next to the majority
  baseline (about 33% by construction of the tertiles), and never tune to
  the test split.
- **Feature computation parses all 1,478 scripts.** Keep it in `train` only.
  Measure the time and mention it in the review packet.
- **`pred_contribs` returns a column per feature plus a bias column for each
  class.** Use the predicted class's slice.
- **Keep feature and metric functions pure.** File I/O belongs in the CLI
  functions only.
- **Use escapes, not raw separator characters,** in test strings (lesson
  from F-04).


<!-- blueprint:completion {"schemaVersion":2,"specBytes":10020,"specSha256":"c9012a6b8f8f88cce9c8427c5d9742bb42f90a4e8627dfb5b6bdf36a005c6f29","branch":"refs/heads/feature/reception-baseline-shap","head":"8a13c8f1ac2787557f67d34638504b7b7db2a4b9","baseRef":"refs/heads/main","baseCommit":"8a13c8f1ac2787557f67d34638504b7b7db2a4b9","sourceTree":"a628542d2705eb79a73afc898f90c192a3f9698b","landing":"local-merge","absentOptional":[]} -->

## Model results

Generated by `train` on 2026-12-07 (1,478 films, 16 skipped: each script parses to one
scene with no heading). The output files are gitignored, so this is the durable record.
Test accuracy is below the majority baseline because the test split is skewed toward
`high` (68 of 148); validation beats its baseline.

Secondary baseline: XGBoost on script structure features, predicting the tertile of TMDB vote_average (audience rating). Not a box-office prediction.

- Tier cut points (train split): low < 6.647 <= medium < 7.300 <= high
- Films: {'train': 1176, 'test': 148, 'validation': 138}
- Skipped (invalid XML or no headed scenes): 16
- Majority tier in train: high
- Model: 200 rounds, max_depth 3, eta 0.05, seed 0

### Validation (n=138)

- Accuracy: 0.391
- Macro-F1: 0.389
- Majority-tier baseline accuracy: 0.283

| true \ predicted | low | medium | high |
|---|---|---|---|
| low | 22 | 5 | 17 |
| medium | 23 | 17 | 15 |
| high | 13 | 11 | 15 |

### Test (n=148)

- Accuracy: 0.365
- Macro-F1: 0.349
- Majority-tier baseline accuracy: 0.459

| true \ predicted | low | medium | high |
|---|---|---|---|
| low | 14 | 7 | 16 |
| medium | 18 | 11 | 14 |
| high | 17 | 22 | 29 |

### Global importance (test split)

Mean |SHAP| toward each film's predicted tier, in raw margin units.

| feature | mean abs SHAP |
|---|---|
| total_words | 0.1180 |
| top3_speech_share | 0.1149 |
| night_share | 0.0954 |
| character_count | 0.0904 |
| speeches_per_scene | 0.0765 |
| scene_words_cv | 0.0698 |
| dialogue_scene_share | 0.0670 |
| scene_count | 0.0656 |
| int_share | 0.0560 |
| graph_density | 0.0459 |
| mean_scene_words | 0.0442 |
| top_speech_share | 0.0420 |
| short_scene_share | 0.0404 |
| long_scene_share | 0.0383 |
| median_scene_words | 0.0176 |

## Try it now

From the repo root (local data only, no API call):

```powershell
.\.venv\Scripts\python.exe -m src.reception.baseline train
.\.venv\Scripts\python.exe -m src.reception.baseline predict tt0134273
```

Expected: `train` prints "Trained on 1176 films ... skipped 16", then validation
accuracy 0.391 (majority 0.283) and test accuracy 0.365 (majority 0.459).
`predict` prints `8MM (tt0134273): tier low` with probabilities low 0.40,
medium 0.21, high 0.39 and five contributions starting with
`speeches_per_scene: +0.219`; the prediction JSON's caveats end with "This film
was in the training data, so the estimate is optimistic."
