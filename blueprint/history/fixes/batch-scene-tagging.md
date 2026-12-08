# Fix: Batch scene tagging

**Type:** Fix
**Status:** verified
**Branch:** `fix/batch-scene-tagging`

## The problem

The Gemini scene tagger (`src/analysis/scene_tagger.py`) sends one request
per scene, and the free tier allows 20 requests a day.

- One film takes weeks. 8MM has 282 scenes, about 14 days of quota.
- The dataset has 1,478 films and about 199,500 scenes, so tagging even a
  handful of films for reports is impractical.

Each answer is three short fields, so most of a request's cost is the fixed
instructions and the label definitions repeated for every scene.

## The fix

Send several scenes in one Gemini request, behind an opt-in `--batch N`. The
default stays one scene per request until the benchmark shows batching keeps
quality.

- **Batch prompt** (`build_batch_prompt(scenes)`):
  - the same instructions and label definitions as `build_prompt`, given once;
  - then each scene as `SCENE <index>` with its heading and text, still cut
    at `MAX_SCENE_CHARS` each;
  - the model answers `{"scenes": [{"scene_index", "emotion", "intensity",
    "narrative_function"}, ...]}`, one entry per scene;
  - `BATCH_RESPONSE_SCHEMA` wraps the existing per-scene schema in that
    array.
  - The single-scene prompt and schema are unchanged.
- **Batch size:**
  - `--batch N` (1–20) sets the most scenes per request;
  - a request also closes once its scene text passes `MAX_BATCH_CHARS`
    (40,000 characters), so a few long scenes don't make one huge request;
  - a single scene longer than that still goes alone.
- **Checking the answer** (`parse_batch_response(text, scene_indexes)`):
  - each entry is validated as a `SceneAnalysis`, and its `scene_index` must
    belong to this batch;
  - a missing, duplicate, unknown or invalid entry fails only that scene;
  - an answer that isn't JSON, or has no `scenes` list, fails every scene in
    the batch;
  - failed scenes are not saved, so `--resume` (tagger) or a rerun
    (benchmark) tries them again later. No automatic re-request, which would
    spend quota.
- **Wiring:**
  - `tag_scenes(..., batch_size=1)` groups headed scenes into batches when
    the batch size is above 1;
  - progress lines, `save`, the failure counts and `GeminiStopped` work as
    now;
  - `make_gemini_generate(..., schema=RESPONSE_SCHEMA)` lets the batch path
    pass `BATCH_RESPONSE_SCHEMA`;
  - the request timeout goes from 60 s to 120 s, because a batch takes
    longer to answer.
- **Commands:**
  - `scene_tagger ... --batch N` is for Gemini only; with
    `--backend ollama` it is an argument error;
  - `emotion_benchmark tag --batch N` and `report --batch` use their own files
    (`model_tags.batch.jsonl`, `report.batch.md`), so the batch numbers sit
    next to the single-scene ones and never overwrite them.
- **Must not break:**
  - one scene per request stays the default and is byte-identical;
  - output files and formats are unchanged;
  - `--resume`, `--limit`, retries and the clean daily stop work as now.
    `--limit` still counts scenes, not requests;
  - never write `labels.jsonl` or the other model-tag files.

## Build steps

- [x] **Step 1 - Batch prompt, schema, parsing and grouping**
  - In `scene_tagger.py`:
    - `build_batch_prompt`, `BATCH_RESPONSE_SCHEMA`, `parse_batch_response`;
    - grouping by `batch_size` and `MAX_BATCH_CHARS` inside `tag_scenes`;
    - the `schema` parameter on `make_gemini_generate`;
    - the 120 s timeout.
  - Tests:
    - the prompt holds the label definitions once and every scene's index,
      heading and text;
    - grouping respects both limits, and one oversized scene goes alone;
    - a full answer yields every scene;
    - a missing, duplicate, unknown or invalid entry fails only that scene;
    - an answer that isn't JSON fails the whole batch;
    - `save` and `progress` are called per scene;
    - `batch_size=1` sends exactly today's single-scene prompts.

  *Done when:* those tests pass.

- [x] **Step 2 - `--batch` on the tagger and the benchmark**
  - The tagger's `--batch N`: Gemini only, range 1–20. The start line names
    the batch size.
  - The benchmark's `tag --batch N` and `report --batch`, with the batch
    files. The 13 s pause is now per request.
  - Tests:
    - `--batch 3 --limit 7` sends 3 requests and saves 7 lines;
    - `--batch` with `--backend ollama` is rejected;
    - `--resume` with `--batch` skips tagged scenes;
    - benchmark `tag --batch` writes `model_tags.batch.jsonl` and pauses
      between requests only;
    - `report --batch` writes `report.batch.md`, and the other files are
      untouched.

  *Done when:* `python -m pytest` passes.

## Verify

- `python -m pytest`.
- These are live Gemini calls; run them only with the user's go-ahead, and
  only on a day with quota left:
  - `python -m src.benchmark.emotion_benchmark tag --batch 15` tags the 60
    benchmark scenes in 4 requests.
  - `report --batch` scores them. Compare with the single-scene Gemini report
    once the single re-tag reaches 60. Same prompt text per scene; the
    difference is batching.
  - If batching holds up, `python -m src.analysis.scene_tagger tt0134273
    --resume --all --batch 15` finishes 8MM in about 19 requests.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":5206,"specSha256":"8d0e8bdadfed6e65cd0cd2561ce8c97a982cf1a9b9fd13321de1d10d3f393815","branch":"refs/heads/fix/batch-scene-tagging","head":"edefe3c88b63573f4ab1dc98567043ba9efb37be","baseRef":"refs/heads/main","baseCommit":"edefe3c88b63573f4ab1dc98567043ba9efb37be","sourceTree":"8852eb02c3e3f059efe4bdfdb4bbce25657b9452","landing":"local-merge","absentOptional":[]} -->

## Results

Checked on 2026-12-08:

- `python -m pytest`: 405 passed. Batch tests cover the prompt, grouping by
  size and by `MAX_BATCH_CHARS`, full and partial answers (missing,
  duplicate, unknown, invalid entries), unreadable answers, per-scene
  `save`/`progress`, `--batch` argument checks, `--resume` with `--batch`,
  and the separate benchmark batch files.
- Offline count on the real 8MM file: its 277 untagged scenes group into
  19 requests at `--batch 15`; the largest prompt is about 24,500 characters.
- No live Gemini call was made. Batch tagging quality is not benchmarked yet;
  one scene per request stays the default until it is.

## Try it now

Live Gemini calls; run on a day with quota left:

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark tag --batch 15
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark report --batch
.\.venv\Scripts\python.exe -m src.analysis.scene_tagger tt0134273 --resume --all --batch 15
```

1. `tag --batch 15` tags the 60 benchmark scenes in 4 requests into
   `model_tags.batch.jsonl`, pausing 13 s between requests.
2. `report --batch` writes `report.batch.md`; compare it with the
   single-scene Gemini report once that re-tag reaches 60.
3. If batching holds up, the 8MM command finishes the film in about 19
   requests, printing "up to 15 scenes per request" on its start line.
