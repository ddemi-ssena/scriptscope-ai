# Feature: Transformer emotion benchmark

**From build-plan:** feature 11a
**Build attempt:** 1

**Branch:** feature/transformer-emotion-benchmark
**Status:** verified

## Goal

Feature 11 needs emotion tags for about 150-200 films (about 21,000 scenes).
The free Gemini tier allows only 20 requests a day, and the local Ollama model
is weak (emotion accuracy 0.517). This feature measures a third option before
11b picks a backend: a local transformer emotion classifier that outputs the
same 7 labels (Ekman 6 + neutral). It runs on the 60 hand-labelled benchmark
scenes, next to the Gemini and Ollama results. The output is the numbers and
a recommendation; the user decides the backend at review.

## In scope

- A small classifier module that:
  - loads a Hugging Face `text-classification` model through `transformers`;
  - splits long scenes into chunks, because the model reads at most 512
    tokens;
  - averages the chunk probabilities into one emotion plus a score.
- A `transformer` backend for the benchmark's `tag` and `report` commands.
  It writes `model_tags.transformer.jsonl` and `report.transformer.md`.
- The report scores emotion only, since the classifier gives no narrative
  function.
- A README benchmark row and a short findings note.
- `transformers` and `torch` stay optional, outside `requirements.txt` (changed at
  review, after the result): the backend tells the user how to install them.

## Out of scope

- Tagging any full film or corpus, and adding the backend to
  `src/analysis/scene_tagger.py` (that is 11b).
- Narrative function from the classifier.
- Fine-tuning or training a model.
- Trying several models or chunk strategies beyond the one in step 1. Another
  try is a separate decision after the numbers are in.
- Changing `ModelTag`, the Gemini and Ollama tag files, or their reports.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/transformer-emotion-benchmark`.

## Build steps

- [x] **1. Classifier module.** Add `transformers` and `torch` to
  `requirements.txt` and install them in `.venv`. The project runs Python
  3.14, so check first that a `torch` wheel installs; if it does not, stop and
  report.

  Add `src/analysis/emotion_classifier.py` with:
  - `EMOTION_MODEL = "j-hartmann/emotion-english-distilroberta-base"`;
  - a `Classify` callable type: a list of texts in, per text a dict of
    label to probability out;
  - `make_transformer_classify()`, which builds the real pipeline lazily
    (import inside the function), with `top_k=None` and `truncation=True`;
  - `classify_scene(text, classify) -> tuple[Emotion, float]`.

  `classify_scene` splits the text on whitespace into chunks of at most
  `CHUNK_WORDS = 300` words, classifies all chunks in one call, and averages
  the probabilities weighted by chunk word count. The emotion is the argmax;
  the score is its averaged probability. Empty text returns
  `("neutral", 1.0)` without calling the model.

  Before writing the label mapping, confirm on the first real load that the
  model's labels are exactly the 7 `Emotion` values. Also confirm the model's
  license on its Hugging Face card. Stop if either differs. The model downloads
  once (~330 MB) into the Hugging Face cache, outside the repo.
  **Done when:** `tests/test_emotion_classifier.py` passes with a fake
  `Classify` and no download. It covers chunking at the word limit, weighted
  averaging, argmax plus score, empty text, and an unknown label raising
  `ValueError`. A one-line real check prints a valid emotion for a short
  sentence.

- [x] **2. Benchmark backend.**
  - **Record:** add `EmotionTag(sample_id, emotion, intensity)` to
    `src/schemas/benchmark.py`. Intensity uses the same strict 0-1 rule as
    `ModelTag`.
  - **Tagging:** in `src/benchmark/emotion_benchmark.py`, accept
    `--backend transformer` for `tag` and `report`, but not `--batch`.
    `cmd_tag` with this backend resumes from the existing file like the
    others, appends `EmotionTag` lines to `model_tags.transformer.jsonl`, and
    never pauses or calls Gemini.
  - **Report:** `build_report` skips the "Narrative function" section when the
    tags carry no narrative function, and notes "Narrative function: not
    tagged by this backend". `cmd_report` names the tagger
    `transformer (<EMOTION_MODEL>)`.
  - **Existing files:** the Gemini, batch and Ollama paths and their files are
    unchanged.
  - **Docs:** update the module docstring's usage line.

  **Done when:** new tests in `tests/test_emotion_benchmark.py` (fake
  `Classify`) show:
  - tags go to their own file and the run resumes;
  - there are no sleeps;
  - `--backend transformer --batch 2` is rejected;
  - the report has the Emotion section and no Narrative section;
  - the existing Gemini and Ollama tests pass unchanged.

  `python -m pytest` is green.

- [x] **3. Run and record.** Run `python -m src.benchmark.emotion_benchmark
  tag --backend transformer`, then the same with `report`. Record in
  `## Results` of this file:
  - accuracy and kappa;
  - the confusion pattern next to Gemini (0.817 / 0.764) and Ollama
    (0.517 / 0.416);
  - the run time;
  - an estimate for ~21,000 scenes, from the measured per-scene time.

  Add a README Benchmark row
  (`Transformer <model>, emotion only`, narrative cells `-`) and one sentence
  of findings.
  **Done when:** `report.transformer.md` exists with 60 scored pairs, Results
  holds the numbers and a backend recommendation for 11b, and the README row
  matches the report.

## Files / areas

- `requirements.txt` - unchanged; `transformers` and `torch` stay optional (review change)
- `src/analysis/emotion_classifier.py` (new) - chunking, averaging, lazy pipeline
- `src/schemas/benchmark.py` - `EmotionTag`
- `src/benchmark/emotion_benchmark.py` - `transformer` backend for tag/report
- `tests/test_emotion_classifier.py` (new), `tests/test_emotion_benchmark.py`
- `README.md` - Benchmark table row

## Data / contracts

- `model_tags.transformer.jsonl` holds one `EmotionTag` JSON line per sample:
  `{"sample_id": int, "emotion": Emotion, "intensity": float}`. It is
  append-only and read with the existing `read_records`, which rejects
  duplicate or unknown ids. The file is local and gitignored under
  `data/processed/benchmark/`.
- `intensity` here is the classifier's averaged probability for the chosen
  label. It is not the LLM's 0-1 strength judgement and must not be compared
  with it. Results states this.
- Optional dependencies, not in `requirements.txt`: `transformers` and `torch`.
  Benchmark scene text stays on
  the machine. The only network use is the one-time model download.

## Testing

- Unit tests with fake classifiers run under `python -m pytest`; no test
  downloads a model or imports `torch`.
- The real model run in step 3 is evidence recorded in Results, not a test.
- No browser or UI changes.

## Notes for the AI

- Keep `transformers` imports inside `make_transformer_classify`. Then
  `pytest` and the other commands do not pay torch's import time, and still
  work if torch is missing.
- Use the backend name `transformer` in a benchmark-local tuple
  (`BENCHMARK_BACKENDS = BACKENDS + ("transformer",)`); do not change
  `scene_tagger.BACKENDS`.
- The Ollama run measured about 12.5 s per scene. Report the classifier's
  measured time, not a guess.
- License: the model card (revision `0e1cd914e3d46199ed785853e12b57304e04178b`)
  declares no license. The user decided on 2026-12-11 to use it for this local
  benchmark only: it is not redistributed or committed. Revisit before 11b uses
  it for the corpus or before any product use.
- Untracked `draft.txt` in the repo root is the user's; leave it alone. The
  uncommitted plan and overview edits (11a/11b and the regenerated overview)
  belong to this feature's commit.

## Open questions

- **Backend choice for 11b:** decided by the user after step 3. This spec only
  produces the evidence and a recommendation.

## Results

Checked on 2026-12-11:

- `torch` 2.15.0 and `transformers` 5.27.1 installed on Python 3.14.0 with no
  problems.
- The model's labels are exactly the 7 `Emotion` values
  (`anger, disgust, fear, joy, neutral, sadness, surprise`).
- The model card declares no license. The user chose to use it for this local
  benchmark only (see Notes).
- `tag --backend transformer`: 60 of 60 scenes tagged, 0 failed, in 20.4 s
  including model load. That is 0.34 s per scene on CPU, so ~21,000 scenes
  would take about 2 hours.
- `report --backend transformer` wrote `report.transformer.md`:

| 60 hand-labelled scenes | Emotion accuracy | Emotion κ |
|---|---|---|
| Gemini, one scene per request (older prompt) | 0.817 | 0.764 |
| Gemini, batched | 0.717 | 0.646 |
| Ollama `llama3.1:8b` | 0.517 | 0.416 |
| Transformer `j-hartmann/emotion-english-distilroberta-base` | **0.417** | **0.265** |

- Main errors: 6 of 23 neutral scenes were tagged fear, and 5 of 9 joy scenes
  were tagged surprise. The model was trained on short social-media text and
  reads screenplay dialogue and action poorly.
- `intensity` in `model_tags.transformer.jsonl` is the classifier's averaged
  probability, not an LLM strength judgement.
- Review change (user's request): `transformers` and `torch` were taken back out
  of `requirements.txt`. Without them, the backend raises `ModuleNotFoundError`
  naming `pip install transformers torch`, covered by a test. Both stay
  installed in this `.venv`.
- `python -m pytest`: 449 passed.

### Recommendation for 11b

Do not use this classifier for the corpus. It is the weakest backend measured:
its κ of 0.265 is below Ollama's 0.416, and its errors are systematic (neutral
read as fear), which would bias Feature 12's norms. Its speed does not make up
for this. The remaining options for 11b are:

1. Local Ollama: free and ~73 h, with known weaker agreement.
2. Paid Gemini: best agreement, small API cost.

The user decides at review. Fine-tuning a classifier on hand labels, or trying
another model, would be new scope.



<!-- blueprint:completion {"schemaVersion":2,"specBytes":10185,"specSha256":"b6c31e65abcae39fe11076d43610e7011b4be73674ee6a5199c5f605428c8e31","branch":"refs/heads/feature/transformer-emotion-benchmark","head":"c6b6a838d3036172585299bd4f025cdca2ca3cd2","baseRef":"refs/heads/main","baseCommit":"c6b6a838d3036172585299bd4f025cdca2ca3cd2","sourceTree":"83d50bf599d4f17a8811b1296687e283caf9d592","landing":"local-merge","absentOptional":[]} -->

## Try it now

Run or do:

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark report --backend transformer
```

Expected:

```
- Tagger: transformer (j-hartmann/emotion-english-distilroberta-base)
...
- Scored pairs: 60
- Accuracy: 0.417
- Cohen's kappa: 0.265
...
Narrative function: not tagged by this backend.
```

This proves:

The saved transformer tags live in their own file and the report scores emotion only. No model is called; `report.transformer.md` is rewritten from the existing file.
