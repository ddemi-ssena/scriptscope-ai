# Feature: Local Ollama scene tagger

**From build-plan:** feature 9
**Build attempt:** 1
**Status:** verified
**Branch:** `feature/local-ollama-scene-tagger`

## Goal

Tag scenes with the local Ollama model instead of Gemini when asked:

- same `SceneAnalysis` output;
- no scene text leaves the machine;
- no daily quota.

Score it on the 60-scene emotion benchmark next to Gemini, so the user can
decide whether it is good enough to tag whole films. Today only 5 of 8MM's
282 scenes are tagged, because Gemini's free tier allows about 20 requests a
day and the tagger makes one per scene.

## In scope

- **Shared Ollama client.** Move `make_ollama_generate` from
  `src/report/assessment.py` to a new `src/llm/ollama.py`.
  - It gains an optional `response_format` (a JSON schema sent as Ollama's
    `format`) and keeps its current error messages.
  - `assessment.py` imports it from there, unchanged in behavior.
  - The move is needed because `assessment.py` imports
    `src.analysis.scene_tagger`, so the tagger can't import from it without a
    cycle.
- **Tagger backend.** `python -m src.analysis.scene_tagger <imdb_id> ...
  --backend {gemini,ollama}`:
  - the default stays `gemini`, so existing commands behave as today;
  - `ollama` uses `llama3.1:8b` with the existing `RESPONSE_SCHEMA` as the
    format, temperature 0, seed 0;
  - same prompt (`build_prompt`), same parsing (`parse_response`), same output
    file `data/processed/scene_analysis/<imdb_id>.jsonl`, same
    `--limit`/`--all`/`--overwrite` rules;
  - the run prints the backend and model, and prints a progress line every 10
    tagged scenes with the average seconds per scene, so an hour-long film run
    shows it is alive.
- **Benchmark backend.** `python -m src.benchmark.emotion_benchmark tag
  --backend ollama` and `report --backend ollama`:
  - Ollama tags go to `model_tags.ollama.jsonl` and the report to
    `report.ollama.md`; it is resumable like the Gemini tag command;
  - no 13-second pause between Ollama requests (the pause exists for Gemini's
    per-minute quota);
  - the Gemini files (`model_tags.jsonl`, `model_tags.v1.jsonl`, `report.md`)
    and `labels.jsonl` are never written by the Ollama path;
  - without `--backend`, both commands behave exactly as today.
- **Coverage hint.** The coverage report's "no scene tags yet" reason names
  both options (`--all` with Gemini, or `--all --backend ollama` locally).
- **Real runs:**
  - the 60-scene Ollama benchmark;
  - then, only if the user agrees after reading the numbers, a full 8MM tag
    with `--all --backend ollama --overwrite`.

## Out of scope

- Retries, backoff, quota handling or batching for Gemini (the separate
  robustness `/fix`).
- Resuming an interrupted whole-film run: the file is still written at the
  end, as today. An interrupted Ollama run costs time, not quota.
- Recording which backend tagged a file. `SceneAnalysis` lines stay as they
  are.
- Choosing a different local model, a pass mark, or changes to the prompt.
- Tagging from the web UI or inside `run_report`.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then one review packet.
Checkpoint commits are disabled. `/complete` makes the single feature commit.

## Build steps

- [x] **Step 1 - Shared Ollama client and tagger backend**
  - Create `src/llm/__init__.py` and `src/llm/ollama.py` with
    `OLLAMA_MODEL`, `OLLAMA_URL`, `TIMEOUT_SECONDS` and
    `make_ollama_generate(model, url, response_format=None)`, moved from
    `assessment.py`. The request body includes `"format": response_format`
    only when it is given.
  - `assessment.py` re-exports the names it used (`OLLAMA_MODEL`,
    `make_ollama_generate`) so `coverage.py` and its CLI are unchanged.
  - `scene_tagger.py`:
    - `--backend` argument;
    - `make_ollama_tag_generate()` returns the shared client with
      `RESPONSE_SCHEMA`;
    - an optional `progress` callback in `tag_scenes`, called after each
      scene;
    - `main` prints the backend line and a progress line every 10 scenes.
  - Update the coverage skip message and its test.
  - Tests:
    - move the Ollama client tests to `tests/test_llm_ollama.py`, patching
      the new module;
    - a request with `response_format` carries `format`, and one without it
      doesn't;
    - `--backend ollama` calls the Ollama generate and writes the same JSONL;
    - the default backend is still Gemini (the missing-key error appears);
    - progress lines appear every 10 scenes.

  *Done when:* `python -m pytest` passes, and
  `python -m src.analysis.scene_tagger tt0134273 --limit 3 --backend ollama --overwrite`
  writes 3 valid lines with the local model. That run replaces the current
  5-line Gemini file, so make it only with the user's go-ahead, or point
  `OUTPUT_DIR` at a scratch folder for the check.

- [x] **Step 2 - Benchmark with Ollama**
  - `emotion_benchmark.py`: `--backend {gemini,ollama}` on `tag` and
    `report`. The file names come from the backend, the pause applies to
    Gemini only, and the help text names the backend.
  - Tests:
    - Ollama tags append to `model_tags.ollama.jsonl` and resume;
    - no sleep between Ollama requests;
    - Gemini files are untouched;
    - `report --backend ollama` scores the Ollama file into
      `report.ollama.md`;
    - the default commands are unchanged (the existing tests still pass).

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.benchmark.emotion_benchmark tag --backend ollama` tags all
    60 sample scenes (expect about 10 minutes; run it in the background);
  - `report --backend ollama` writes `report.ollama.md`;
  - the final packet sets its emotion and narrative-function accuracy and
    kappa next to Gemini's `report.md`.

## Files / areas

- New: `src/llm/__init__.py`, `src/llm/ollama.py`, `tests/test_llm_ollama.py`
- `src/report/assessment.py` (client moved out),
  `tests/test_report_assessment.py` (client tests moved out)
- `src/analysis/scene_tagger.py`, `tests/test_scene_tagger.py`
- `src/benchmark/emotion_benchmark.py`, `tests/test_emotion_benchmark.py`
- `src/report/coverage.py` (skip message), `tests/test_report_coverage.py`

## Data / contracts

- The tagger output is unchanged: `SceneAnalysis` JSON lines in
  `data/processed/scene_analysis/<imdb_id>.jsonl`. The coverage report reads
  them the same way whichever backend made them.
- New local files: `data/processed/benchmark/model_tags.ollama.jsonl`
  (`ModelTag` lines) and `report.ollama.md`. Both are gitignored, like the
  rest of `data/processed/`.
- Ollama request:
  `POST http://localhost:11434/api/generate` with body `{"model", "prompt",
  "stream": false, "options": {"temperature": 0, "seed": 0}, "format":
  <RESPONSE_SCHEMA>}`. The answer text goes through `parse_response`, so a
  bad answer is a per-scene `TaggingError`, exactly as with Gemini.
- Errors:
  - "Ollama isn't running", a missing model or another HTTP error stops the
    run, as a network error does for Gemini;
  - the benchmark keeps every tag it already appended.

## Testing

- Tests use fake `generate` functions and a patched `urlopen`. No test calls
  Ollama or Gemini.
- Real runs use only the local model. No Gemini call is made in this feature.

## Notes for the AI

- Never write `data/processed/benchmark/labels.jsonl`. Never overwrite
  `model_tags.jsonl` or `model_tags.v1.jsonl`.
- MovieSum scripts are copyrighted research data: print at most short
  excerpts, and keep every output local.
- **Gemini comparison caveat:** `report.md` (emotion accuracy 0.817, kappa
  0.764; narrative function 0.583, kappa 0.489) was scored from
  `model_tags.v1.jsonl`, which used the earlier prompt. Narrative-function
  cues were added since then. The current-prompt Gemini re-tag stopped at 16
  of 60 because of the free-tier quota. Ollama runs the current prompt, so the
  comparison is not like for like on narrative function. State this in the
  packet. Don't finish the Gemini re-tag without the user's approval.
- The earlier timing estimate (5–15 s per scene) is a guess. Report the
  measured average from the benchmark run.
- No new dependency: the Ollama client uses the standard library only.

## Open questions

- **8MM's existing Gemini tags:** a full Ollama run overwrites the 5
  Gemini-tagged scenes in `tt0134273.jsonl`. The default plan is to ask before
  that run. If you'd rather keep them, say so and the Ollama file for 8MM gets
  written elsewhere for comparison.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8465,"specSha256":"7e2bc183b64fbf3362aaf19a8544f766be513bc9a64477b67b148b217ca30481","branch":"refs/heads/feature/local-ollama-scene-tagger","head":"0cc2e5e1d230695bd5fff90663115365e153920c","baseRef":"refs/heads/main","baseCommit":"0cc2e5e1d230695bd5fff90663115365e153920c","sourceTree":"d4f31277e2fc476e9f7efb8ff309d5c4501a1151","landing":"local-merge","absentOptional":[]} -->

## Results

Checked on 2026-12-08:

- `python -m pytest`: 368 passed.
- 3 8MM scenes tagged with `--backend ollama` into a scratch folder: 3 valid
  lines in about 51 s, including model load. 8MM's 5 Gemini tags were not
  touched.
- `python -m src.benchmark.emotion_benchmark tag --backend ollama`: 60 of 60
  tagged, 0 failed. The first run was cut off after 6 scenes when the session
  ended, and the resume tagged the other 54 in 11 min 17 s (about 12.5 s per
  scene).
- `report --backend ollama` wrote `report.ollama.md`:

| 60 hand-labelled scenes | Gemini (`report.md`) | Ollama `llama3.1:8b` |
|---|---|---|
| Emotion accuracy | 0.817 | 0.517 |
| Emotion kappa | 0.764 | 0.416 |
| Narrative function accuracy | 0.583 | 0.433 |
| Narrative function kappa | 0.489 | 0.314 |

- Emotion is like for like (its prompt part is unchanged since Gemini's run);
  Ollama's main error is neutral scenes tagged sadness (6 of 18).
  Narrative function is not like for like: Gemini's numbers come from the
  older prompt.
- Outcome: agreement does not hold up, so no full film was tagged with Ollama.
  The backend stays as an opt-in, measured option; Gemini remains the default.

## Try it now

From the repo root, with Ollama running:

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark report --backend ollama
.\.venv\Scripts\python.exe -m src.analysis.scene_tagger tt0134273 --limit 3 --backend ollama
```

1. The first command prints the Ollama scores above and rewrites
   `data/processed/benchmark/report.ollama.md` (no model calls).
2. The second refuses to run because `tt0134273.jsonl` already exists, unless
   `--overwrite` is added; with a film that has no tags yet it prints
   "tagging 3 scenes with ollama (llama3.1:8b)" and writes 3 lines.
