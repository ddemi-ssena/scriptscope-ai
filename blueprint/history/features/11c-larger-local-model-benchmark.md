# Feature: Larger local model benchmark

**From build-plan:** feature 11c
**Build attempt:** 1

**Branch:** feature/larger-local-model-benchmark
**Status:** verified

## Goal

11b must tag ~21,000 scenes. Free Gemini allows 20 requests a day, the local
`llama3.1:8b` is weak (emotion κ 0.416), and 11a's transformer was weaker still
(κ 0.265). The user has a 12 GB+ NVIDIA GPU, which runs a 14B-class model. This
feature lets the benchmark pick the Ollama model by name and scores a larger
local model on the 60 hand-labelled scenes. The result shows whether free local
tagging is good enough to replace Gemini for 11b.

## In scope

- `make_ollama_tag_generate(model=OLLAMA_MODEL)` in
  `src/analysis/scene_tagger.py` takes a model name. Its default and every
  current caller stay unchanged.
- `--ollama-model NAME` on the benchmark's `tag` and `report` commands, valid
  only with `--backend ollama`. The default `llama3.1:8b` keeps the existing
  `model_tags.ollama.jsonl` and `report.ollama.md`. Any other model gets its own
  `model_tags.ollama-<slug>.jsonl` and `report.ollama-<slug>.md`, so earlier
  results are never resumed into or overwritten.
- The report names the model: `ollama (<model>)`.
- One real run of a 14B-class model on the 60 scenes. The numbers go to Results
  and a README Benchmark row.

## Out of scope

- A model option on `python -m src.analysis.scene_tagger` (corpus tagging is
  11b; it adds the option there if the result holds up).
- Prompt changes. The larger model gets exactly the prompt `llama3.1:8b` got.
- Batching for Ollama, GPU settings, or Ollama installation.
- Trying more than one larger model. Another model is a new decision after
  the numbers are in.
- Changing `OLLAMA_MODEL`, which the Script Doctor assessment also uses.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/larger-local-model-benchmark`.

## Build steps

- [x] **1. Model name through the benchmark.**
  - **Tagger:** `make_ollama_tag_generate(model: str = OLLAMA_MODEL)` passes the
    model to `ollama.make_ollama_generate`.
  - **Benchmark flag:** in `src/benchmark/emotion_benchmark.py`, add
    `--ollama-model` to `tag` and `report`. The default is `OLLAMA_MODEL`. Any
    other value is an argparse error unless the backend is `ollama`.
  - **File naming:** files are named through one helper, `_ollama_files(model)`.
    It returns `"ollama"` for the default model and `"ollama-<slug>"`
    otherwise, where the slug is the lowercased name with each run of
    characters other than letters or digits replaced by one `-`
    (`qwen2.5:14b` -> `qwen2-5-14b`).
  - **Tagging:** `cmd_tag` builds the generate function with that model and
    writes to the matching file.
  - **Report:** `cmd_report` reads and writes the matching files, and names
    the tagger `ollama (<model>)`.
  - **Docs:** update the module docstring.

  **Done when:** new tests in `tests/test_emotion_benchmark.py` (fake generate,
  no Ollama) show:
  - `--ollama-model qwen2.5:14b` writes `model_tags.ollama-qwen2-5-14b.jsonl`
    and leaves `model_tags.ollama.jsonl` byte-identical;
  - a resume uses the same file;
  - `make_ollama_tag_generate` receives the model;
  - the report file and tagger line name the model;
  - `--ollama-model x` without `--backend ollama` is rejected;
  - the default path still writes `model_tags.ollama.jsonl`.

  The existing Ollama tests pass unchanged, and `python -m pytest` is green.

- [x] **2. Run the larger model.** Run `ollama list` to see what is installed.
  If the command is unavailable to the agent, ask the user. Use `qwen2.5:14b`
  unless a newer 14B-class instruction model is already installed. If none is
  installed, ask the user to run `ollama pull <model>`: the agent does not
  download multi-GB models on its own. Then run:
  - `python -m src.benchmark.emotion_benchmark tag --backend ollama
    --ollama-model <model>`;
  - the same `report` command.

  **Done when:** the report file exists with 60 scored pairs, or every failure
  is listed.

- [x] **3. Record.** Add to `## Results` of this file:
  - emotion and narrative-function accuracy and κ next to Gemini
    (0.817 / 0.764; 0.583 / 0.489), batched Gemini (0.717 / 0.646;
    0.583 / 0.498) and `llama3.1:8b` (0.517 / 0.416; 0.433 / 0.314);
  - the main confusion pattern;
  - the measured seconds per scene, and an estimate for ~21,000 scenes.

  Write a recommendation for 11b. As agreed in chat, local tagging is
  competitive when emotion κ reaches about 0.6. Add a README Benchmark row.
  **Done when:** Results holds the numbers, the estimate and the
  recommendation, and the README row matches the report.

## Files / areas

- `src/analysis/scene_tagger.py` - `make_ollama_tag_generate(model)`
- `src/benchmark/emotion_benchmark.py` - `--ollama-model`, per-model file names,
  tagger line
- `tests/test_emotion_benchmark.py`
- `README.md` - Benchmark row

## Data / contracts

- New files under the gitignored `data/processed/benchmark/` directory:
  - `model_tags.ollama-<slug>.jsonl` holds the same `ModelTag` lines as
    `model_tags.ollama.jsonl`, append-only and resumable;
  - `report.ollama-<slug>.md` holds the report.
- Existing benchmark files are never renamed, rewritten or resumed into by a
  different model.
- No new dependency. Scene text goes only to localhost Ollama.

## Testing

- Unit tests with fake generate functions run under `python -m pytest`; no
  test needs Ollama or a GPU.
- The real 60-scene run is evidence recorded in Results, not a test.

## Notes for the AI

- The earlier `llama3.1:8b` run took ~12.5 s per scene on this machine. Its
  timing does not predict the GPU run; report what is measured.
- The narrative-function prompt is the current one. Gemini's single-scene
  numbers come from the older prompt, so the narrative function comparison
  with Gemini is not like for like. Say so in Results.
- Untracked `draft.txt` in the repo root is the user's; leave it alone. The
  uncommitted 11c plan line and the regenerated overview belong to this
  feature's commit.

## Results

Run on 2026-12-12: `qwen2.5:14b`, 60/60 scenes tagged, 0 failures, same prompt
as `llama3.1:8b`. Report: `data/processed/benchmark/report.ollama-qwen2-5-14b.md`.

| Tagger | Emotion acc. | Emotion κ | Narrative acc. | Narrative κ |
|---|---|---|---|---|
| Gemini, one scene per request | 0.817 | 0.764 | 0.583 | 0.489 |
| Gemini, batched | 0.717 | 0.646 | 0.583 | 0.498 |
| Ollama `llama3.1:8b` | 0.517 | 0.416 | 0.433 | 0.314 |
| **Ollama `qwen2.5:14b`** | **0.600** | **0.515** | **0.333** | **0.194** |

Gemini's single-scene narrative numbers come from the older prompt, so that
column is not like for like.

- **Emotion:** better than the 8B model (κ +0.10), still well below batched
  Gemini (0.646) and below the agreed 0.6 bar. The main error is neutral scenes
  read as an emotion: 10 of 23 neutral scenes became sadness (4), disgust (3),
  anger, fear or joy. Surprise is also weak (3 of 7; the rest became disgust or fear).
- **Narrative function:** worse than the 8B model. The model never predicts
  `action`, `decision` or `resolution`: the 16 action scenes went to setup (8),
  conflict (6), revelation and transition.
- **Speed:** 1,565 s for 60 scenes, 26 s per scene. `ollama ps` showed the model
  split 67% CPU / 33% GPU, so the GPU did not hold the whole model. At this
  speed ~21,000 scenes take ~152 hours (~6.3 days of continuous running).

**Recommendation for 11b:** do not tag the corpus with `qwen2.5:14b`. Emotion κ
0.515 is below the 0.6 bar, narrative function is the weakest of any tagger,
and the run would take about a week. Use Gemini batched (κ 0.646): either the
free tier with scene subsampling (~30 scenes per film, ~225 requests, ~11 days)
or a paid key. Trying another local model is a new decision, not part of 11b.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8007,"specSha256":"fbf19436861049fe02f3320536b89d94871293997ee58ff6b07648bcf6edd896","branch":"refs/heads/feature/larger-local-model-benchmark","head":"b861665cbb8b87d5d912e699d77afe23fc4a93af","baseRef":"refs/heads/main","baseCommit":"b861665cbb8b87d5d912e699d77afe23fc4a93af","sourceTree":"8e1b031219bd5aca9e38eafe6fadf850bef9e2e0","landing":"local-merge","absentOptional":[]} -->

## Try it now

Rebuild the qwen2.5:14b report from the saved tags (no model is called):

```powershell
python -m src.benchmark.emotion_benchmark report --backend ollama --ollama-model qwen2.5:14b
```

Open `data/processed/benchmark/report.ollama-qwen2-5-14b.md`. Expected: the
tagger line `ollama (qwen2.5:14b)`, 60 scored pairs, emotion accuracy 0.600 and
κ 0.515. `report.ollama.md` (llama3.1:8b) is not touched.
