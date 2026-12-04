# Feature: LLM scene tagger

**From build-plan:** feature 3a
**Build attempt:** 1
**Status:** verified
**Branch:** `feature/llm-scene-tagger`

## Goal

Tag each scene with an emotion and a narrative function using Google Gemini,
as validated `SceneAnalysis` records saved per film. 3b (benchmark) and 3c
(curves) read these records; neither is built here.

## In scope

- `SceneAnalysis` pydantic model with fixed label sets (Data / contracts).
- A new `src/analysis/` package with `scene_tagger.py`:
  - prompt building from a `Scene`;
  - response parsing and validation into `SceneAnalysis`;
  - `tag_scenes` over a film's scenes, skipping and counting failures;
  - a thin Gemini adapter behind a plain function seam, so tests never call
    the API.
- Command `python -m src.analysis.scene_tagger <imdb_id>` that tags one
  film's scenes (5 by default, or all with `--all`) and writes
  `data/processed/scene_analysis/<imdb_id>.jsonl`.
- `google-genai` and `python-dotenv` added to `requirements.txt`.
- Unit tests in `tests/test_scene_tagger.py`.

## Out of scope

- Hand-labeled benchmark and agreement metrics (3b).
- Plots and curves (3c); any plotting dependency.
- Tagging the whole dataset; retries, rate-limit handling, or concurrency.
  Runs are one film at a time and small by default.
- Character-level emotion, multi-label emotion, or confidence calibration.
- Any change to Features 1-2 code or `movies.parquet`.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then produce one review
packet. `workflow.checkpointCommits` is `disabled`, so there are no checkpoint
commits; `/complete` makes the final feature commit. Never accept a review
packet you have not read; split any diff too large to review.

## Build steps

- [x] **Step 1 - Model, prompt, and response parsing** -
  - `SceneAnalysis`, `Emotion`, and `NarrativeFunction` in
    `src/schemas/screenplay.py`.
  - In `src/analysis/scene_tagger.py` (new package `src/analysis/`):
    - `build_prompt(scene: Scene) -> str`: instructions with both label sets
      and their one-line definitions, the JSON shape to return, then the
      scene heading and text. Text longer than `MAX_SCENE_CHARS = 8000` is
      cut and marked `[...truncated]`.
    - `parse_response(text: str, scene_index: int) -> SceneAnalysis`:
      parses JSON, validates against the model, and takes `scene_index`
      from the caller, never from the model. Invalid JSON, a missing field,
      an unknown label, or an out-of-range intensity raises `TaggingError`
      (a `ValueError` subclass) naming the scene index.
  *Done when:* tests cover the prompt content (both label sets, heading,
  text, truncation marker), a valid response, each invalid case, and that
  a model-supplied `scene_index` is ignored; `python -m pytest` passes.
- [x] **Step 2 - Tagging loop and Gemini adapter** -
  - `tag_scenes(scenes, generate) -> tuple[list[SceneAnalysis], dict[str,
    int], dict[int, str]]`, where `generate: Callable[[str], str]` maps a
    prompt to response text. It returns analyses, counts
    (`tagged`, `failed`, `skipped_headless`), and failures (scene index ->
    error message).
    - Scenes with `heading == ""` (leading front matter from Feature 2) are
      skipped and counted.
    - `TaggingError` is caught per scene: recorded as a failure and the loop
      continues. Any other exception (network, auth, quota) propagates.
  - `make_gemini_generate() -> Callable[[str], str]`: reads `GEMINI_API_KEY`
    from the environment and raises a clear error naming the variable and
    `.env` when it is missing or empty, before any request. It calls Gemini
    with temperature 0 and a JSON response type. The model id is the
    constant `GEMINI_MODEL`.
  - Add `google-genai` and `python-dotenv` to `requirements.txt` and install
    them in `.venv`.
  *Done when:* tests with a fake `generate` cover tagging in order, headless
  skipping, a failure in the middle that doesn't stop the loop, a
  non-`TaggingError` exception propagating, the counts, and the missing-key
  error (environment patched, no network); `python -m pytest` passes.
- [x] **Step 3 - Command and output file** -
  - `main(argv=None, generate=None)` with `argparse`: positional `imdb_id`,
    `--limit N` (default 5) or `--all`, and `--overwrite`.
    - Loads `.env` with `python-dotenv`, reads `data/processed/movies.parquet`
      (missing file: `FileNotFoundError` pointing to
      `python -m src.data_prep.merge`), finds the film (unknown `imdb_id`:
      clear error), parses its script with `parse_moviesum_xml`, and tags
      the first N taggable scenes (or all).
    - Writes `data/processed/scene_analysis/<imdb_id>.jsonl`, one
      `SceneAnalysis` JSON object per line in scene order. If the file
      exists and `--overwrite` is not given, it stops before any API call.
    - Prints the counts and each failure.
  *Done when:* tests (temporary folder, fake `generate`) cover the written
  file, `--limit`, `--all`, refusing to overwrite (and `--overwrite`), an
  unknown `imdb_id`, and a missing parquet; `python -m pytest` passes; and
  one live run with `--limit 5` on one film succeeds, run only after the user
  confirms their `GEMINI_API_KEY` is in `.env` and approves sending that
  film's scene text to Gemini. Record the model id, counts, and sample
  output in the review packet.

## Files / areas

- `src/schemas/screenplay.py` - `SceneAnalysis`, `Emotion`,
  `NarrativeFunction`
- `src/analysis/__init__.py`, `src/analysis/scene_tagger.py` - new
- `tests/test_scene_tagger.py` - new
- `requirements.txt` - `google-genai`, `python-dotenv`

## Data / contracts

**`SceneAnalysis`** (pydantic v2):

| Field | Type | Rule |
|---|---|---|
| `scene_index` | int | `Scene.index` of the tagged scene |
| `emotion` | `Emotion` | one of `anger`, `disgust`, `fear`, `joy`, `sadness`, `surprise`, `neutral` (GoEmotions Ekman grouping) |
| `intensity` | float | 0.0-1.0: how strongly the emotion is expressed |
| `narrative_function` | `NarrativeFunction` | one of `setup`, `conflict`, `revelation`, `decision`, `action`, `transition`, `resolution` |

Label definitions given to the model (and later to the 3b hand labeler):

| Narrative function | Meaning |
|---|---|
| `setup` | introduces characters, place, or situation |
| `conflict` | opposition, argument, or obstacle between characters or goals |
| `revelation` | new information changes what a character or the audience knows |
| `decision` | a character makes a choice that changes direction |
| `action` | physical activity drives the scene (chase, fight, escape) |
| `transition` | short connective scene moving time or place |
| `resolution` | a conflict or thread is settled |

**Model response** (what `parse_response` accepts): a JSON object with
`emotion`, `intensity`, `narrative_function`; extra keys are ignored.

**Output file** `data/processed/scene_analysis/<imdb_id>.jsonl` (generated,
gitignored): UTF-8, one `SceneAnalysis.model_dump_json()` per line, ordered
by `scene_index`. Failed and skipped scenes have no line. Never overwritten
without `--overwrite`.

**Secrets:** `GEMINI_API_KEY` only from the environment or `.env` (already
gitignored). Never printed, logged, or written to files.

## Testing

- Test command: `python -m pytest` (configured in `AGENTS.md`); each step
  ships its tests.
- All tests use a fake `generate` and small inline scenes or temporary
  parquet files. No test calls Gemini or needs a key.
- The Step 3 live run is a manual check, gated on the user's approval and
  recorded in the review packet, not a test.

## Notes for the AI

- `GEMINI_MODEL`: check Google's current model list during Step 2 and pick
  a fast, low-cost Flash-tier model id that supports JSON output. Don't
  guess an id from memory; record the chosen id in the review packet.
  Chosen: `gemini-3.6-flash`. `gemini-3.8-flash` (newest stable Flash)
  is listed for the key but every request, including a trivial one, timed
  out with 504 DEADLINE_EXCEEDED; `gemini-3.6-flash` answered in about 1s.
  Requests use a 60s timeout with SDK retries off (failures surface instead
  of hanging) and `thinking_level` LOW.
- Keep the SDK isolated in `make_gemini_generate`; everything else depends
  only on the `generate` function, which is the test seam.
- Validate model output locally with pydantic even if the API is asked for
  JSON; the response is untrusted input.
- Sending scene text to Gemini is an external side effect: never run a live
  call without the user's approval in the current chat.
- MovieSum scripts are copyrighted works distributed for research; the plan
  rules out commercial training on them. Tagging for this local MVP is the
  user's call; mention it at the live-run approval.

## Open questions

- None blocking. `intensity` is the model's own 0-1 judgment; whether 3c
  uses it directly or smooths it is decided in 3c.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8891,"specSha256":"3ad434466533509e9f9dbba9e5099d1d37ea3357831ac38bae35830beb606740","branch":"refs/heads/feature/llm-scene-tagger","head":"531f2d83b4605f85324227e1bd5c486f92ecc540","baseRef":"refs/heads/main","baseCommit":"18a830fb8862809765ccd51e558148f48d1153a6","sourceTree":"adb9407cc1430dcf7d5f8ca8d921fb43215d73f9","landing":"local-merge","absentOptional":[]} -->

## Independent review

**Status:** passed
**Target commit:** 531f2d83b4605f85324227e1bd5c486f92ecc540
**Base commit:** 18a830fb8862809765ccd51e558148f48d1153a6
**Base ref:** main
**Spec hash:** 3ad434466533509e9f9dbba9e5099d1d37ea3357831ac38bae35830beb606740
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-04T13:52:09Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-04T13:53:20Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Commands

- `git rev-parse HEAD`, `git merge-base main HEAD`, `sha256sum blueprint/context/current-feature.md`, `git status --porcelain --untracked-files=all`: pass (HEAD, merge base, and spec hash match the request; only blueprint/context/review.md differed)
- `.venv/Scripts/python.exe -m pytest`: pass (147 passed)
- Offline probe calling `parse_response` with string, boolean, and NaN intensity: string and boolean accepted, NaN rejected (supports F-01)

### Evidence

- Reviewed the full 18a830f..531f2d8 delta: src/analysis/scene_tagger.py, src/analysis/__init__.py, src/schemas/screenplay.py, tests/test_scene_tagger.py, requirements.txt, and the blueprint plan/overview/spec changes.
- Spec contracts checked: label sets match the `Emotion` and `NarrativeFunction` literals (guarded by a test); `scene_index` comes from the caller; `TaggingError` is a `ValueError` naming the scene; headless scenes are skipped and counted; non-`TaggingError` exceptions propagate; overwrite refusal happens before parquet load and any API call; missing key fails before any client is built and the key is never printed.
- Tests use fake `generate` callables and a patched `genai.Client`; `load_dotenv` is patched where `main` would build a real client, so no test reads `.env` or reaches the network.
- Front-matter limit logic in `main` matches `parse_moviesum_xml`, which only emits a headless scene at index 0.

### Findings

- F-01 [P3] open - SceneAnalysis.intensity coerces strings and booleans from model output

### Remaining risk

- The live Gemini run and the chosen model id `gemini-3.6-flash` were not re-verified; this review made no network calls.
- `main` loads the `script` column for every film (movies.parquet is about 135 MB on disk) to tag one film; memory and time cost is unmeasured (performance hypothesis, not a finding).
- No lint, format, or typecheck command is configured, so those signals are unavailable.

## Try it now

From the repo root. Steps 1 and 2 make no API call; step 3 sends scene text
to Gemini and needs `GEMINI_API_KEY` in `.env`.

1. Read the tags from the live 8MM run:

   ```powershell
   type data\processed\scene_analysis\tt0134273.jsonl
   ```

   Expected: 5 lines, `scene_index` 0-4, each with `emotion`, `intensity`,
   and `narrative_function` (the live run tagged all five `neutral`).

2. Confirm an existing output is protected:

   ```powershell
   .\.venv\Scripts\python.exe -m src.analysis.scene_tagger tt0134273
   ```

   Expected: `FileExistsError ... Pass --overwrite to replace it.`

3. Optional, live: tag 3 scenes of another film with
   `.\.venv\Scripts\python.exe -m src.analysis.scene_tagger <imdb_id> --limit 3`
   using any `imdb_id` from `data/processed/movies.parquet`.
