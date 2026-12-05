# Feature: Emotion benchmark

**From build-plan:** feature 3b
**Build attempt:** 1
**Status:** verified
**Branch:** `feature/emotion-benchmark`

## Goal

Measure how well the 3a Gemini tagger agrees with a human on emotion and
narrative function. The user hand-labels a fixed, reproducible sample of 60
scenes in a terminal labeler. The model tags the same scenes, and a report
gives accuracy, Cohen's kappa, and a confusion table for each label set. The
benchmark lives apart from the inference code and only calls it.

## In scope

- New package `src/benchmark/` that imports from `src/analysis/` and never
  changes it.
- Pydantic records for the sample, hand labels, and model tags, in
  `src/schemas/benchmark.py`.
- One command, `python -m src.benchmark.emotion_benchmark <subcommand>`, with
  four subcommands:
  - `sample`: draw 60 scenes, one per film, with a fixed seed;
  - `label`: the terminal labeler;
  - `tag`: tag the sample with the 3a tagger;
  - `report`: score agreement.
- `label` and `tag` save each result as soon as it is made, and on rerun they
  continue where they stopped.
- Metrics written by hand (pure Python/pandas). No new dependency.
- Unit tests for every subcommand's logic, using a fake `generate` function
  and scripted input.

## Out of scope

- Intensity: not hand-labeled and not scored.
- Curves and plots (3c).
- Editing or undoing a saved label from the labeler. The user can edit
  `labels.jsonl` by hand.
- A second labeler or inter-annotator agreement between humans.
- Any change to `src/analysis/`, `src/parser/`, the 3a output files, or
  `movies.parquet`.
- Retries or concurrency for tagging. A rerun continues where it stopped.
  Pacing is in scope (Step 3); retrying a failed request is not.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then produce one review
packet. `workflow.checkpointCommits` is `disabled`, so there are no checkpoint
commits; `/complete` makes the final feature commit. Never accept a review
packet you have not read; split any diff too large to review.

## Build steps

- [x] **Step 1 - Records and `sample`** -
  - Add `BenchmarkScene`, `HandLabel`, and `ModelTag` to
    `src/schemas/benchmark.py` (see Data / contracts).
  - In `src/benchmark/emotion_benchmark.py`, add
    `draw_sample(movies, size, seed) -> list[BenchmarkScene]`:
    1. Sort films by `imdb_id`.
    2. Shuffle them with `random.Random(seed)`.
    3. Walk the shuffled films. For each one, parse the script with
       `parse_moviesum_xml` and pick one random scene whose heading is not
       empty, using the same `Random`.
    4. Skip a film that has no such scene. Stop at `size`.
    5. Number the picked scenes `sample_id` 1..size, in draw order.
    6. If the films run out before `size`, raise `ValueError` naming how many
       scenes were found.
  - Add the `sample` subcommand (`SAMPLE_SIZE = 60`, `SAMPLE_SEED = 3`):
    - it reads `data/processed/movies.parquet` and writes
      `data/processed/benchmark/sample.jsonl`;
    - if the sample file exists, it raises `FileExistsError` and never
      overwrites it, because the labels depend on it;
    - a missing parquet raises `FileNotFoundError` pointing to
      `python -m src.data_prep.merge`.
  *Done when:* tests on a small temporary parquet cover:
  - the same seed gives the same sample;
  - one scene per film;
  - headless scenes are never picked;
  - a film with no taggable scene is skipped;
  - too few films raises `ValueError`;
  - an existing sample is refused.

  `python -m pytest` passes, and a real `sample` run writes 60 lines (local
  only, no network).
- [x] **Step 2 - Terminal labeler (`label`)** -
  - In `src/benchmark/labeler.py`, add
    `run_labeler(scenes, labeled_ids, save, ask=input, show=print) -> dict[str, int]`.
    `ask` and `show` are the test seams.
  - For each sample scene not yet in `labels.jsonl`, it shows a header line:
    position (`Scene k/60`), title, `imdb_id`, and scene index. Then it shows
    the heading and the scene text, cut at the tagger's `MAX_SCENE_CHARS` with
    its `TRUNCATION_MARKER`, so the human sees exactly what the model sees.
  - It asks for emotion and then narrative function. Each prompt is a
    numbered list (1-7, in the order of `EMOTIONS` and
    `NARRATIVE_FUNCTIONS`) plus:
    - `?`: print the one-line definitions the model was given;
    - `s`: skip the scene, saved as a skipped label so it isn't asked again;
    - `q`: quit.
  - Any other input is rejected and the question repeats.
  - A label is saved (appended and flushed) only after both answers are given.
    Quitting, end of input, or Ctrl+C mid-scene saves nothing for that scene
    and ends with a message on how to resume.
  - It never reads or shows model tags.
  - The `label` subcommand:
    - loads `sample.jsonl`;
    - reads existing labels, raising `ValueError` on a duplicate or unknown
      `sample_id`;
    - opens `labels.jsonl` in append mode;
    - runs the labeler;
    - prints counts: labeled this session, skipped, remaining.
  *Done when:* scripted-input tests cover:
  - a full label;
  - invalid input asked again;
  - `?` definitions;
  - skip;
  - quit and end of input saving nothing for the current scene;
  - resume asking only the remaining scenes;
  - truncation;
  - duplicate and unknown ids rejected.

  `python -m pytest` passes.
- [x] **Step 3 - Tag the sample (`tag`)** -
  - Add the `tag` subcommand. For each sample scene not yet in
    `model_tags.jsonl`:
    1. Build a `Scene(index=scene_index, heading, text)`.
    2. Call 3a's `tag_scenes([scene], generate)`.
    3. Append a `ModelTag` for a tagged scene.
  - A `TaggingError` failure is counted and not written, so a rerun retries
    it. Any other error stops the run, keeping the tags already saved.
  - `generate` comes from `make_gemini_generate()` after `load_dotenv()`,
    unless one is passed in (the test seam).
  - It prints counts: tagged this run, failed (with messages), already
    tagged, remaining.
  - It waits `REQUEST_PAUSE_SECONDS = 13` between requests (none before the
    first), which keeps it under the Gemini free tier's 5 requests per
    minute. The wait goes through a `sleep` function that tests replace, so
    no test actually waits. Added after the live run hit
    `429 RESOURCE_EXHAUSTED` (5 per minute; separately, 20 per day). The
    daily limit still means a full run can span several days; resuming
    covers that.
  *Done when:* fake-`generate` tests cover:
  - tags appended in order;
  - resume skips already-tagged scenes;
  - a `TaggingError` is counted and retried on rerun;
  - a network-type error keeps earlier tags;
  - a missing key fails before any request;
  - a pause between requests only, with no pause for a single request.

  `python -m pytest` passes. A live `tag` run on the 60-scene sample
  succeeds, run only after the user approves sending those 60 scenes'
  text to Gemini (`gemini-3.6-flash`) in the current chat.
- [x] **Step 4 - Metrics and `report`** -
  - In `src/benchmark/metrics.py`, add pure functions over (human, model)
    label pairs:
    - `accuracy`;
    - `cohen_kappa`: returns `None` when expected agreement is 1, so it never
      divides by zero;
    - `confusion`: rows are human labels and columns are model labels, over
      the full label set.
  - The `report` subcommand:
    1. Joins hand labels with model tags on `sample_id`.
    2. Scores only pairs where the human label isn't skipped and a model tag
       exists.
    3. For emotion and for narrative function, prints the number scored,
       accuracy, kappa, and the confusion table, plus the counts: sampled,
       labeled, skipped, not yet labeled, not yet tagged.
    4. Writes the same text to `data/processed/benchmark/report.md`, replaced
       on each run because it is generated.
  - With nothing to score it prints the counts and "nothing to score yet"
    instead of failing.
  *Done when:* tests cover:
  - perfect agreement (accuracy 1.0, kappa 1.0);
  - a hand-computed kappa case;
  - `None` kappa when one label dominates both sides;
  - the confusion layout;
  - skipped and untagged rows left out of scoring;
  - the empty case.

  `python -m pytest` passes, and `report` runs on whatever real labels and
  tags exist.

- [x] **Step 5 - Repair review findings F-01 and F-02** -
  - F-01: before the first new record, `_open_append` writes a `
` if the
    file is non-empty and doesn't already end with one, so a hand-edited
    `labels.jsonl` (or a line cut off by a crash) is never joined to the next
    record. The file stays append-only and existing bytes are never changed.
  - F-02: a test checks that the labeler's `scene_text` appears word for word
    in 3a's `build_prompt` for a short scene and for one over
    `MAX_SCENE_CHARS`. `src/analysis/` stays unchanged.
  *Done when:* tests cover appending to a labels file and a tags file with no
  final newline (both records then read back), a file that already ends with
  one getting no blank line, and the F-02 prompt check. `python -m pytest`
  passes, and F-01 and F-02 are marked `fixed` in
  `blueprint/context/findings.md`.

## Files / areas

- `src/schemas/benchmark.py` - new: `BenchmarkScene`, `HandLabel`, `ModelTag`
- `src/benchmark/__init__.py`, `emotion_benchmark.py`, `labeler.py`,
  `metrics.py` - new
- `tests/test_emotion_benchmark.py`, `tests/test_labeler.py`,
  `tests/test_metrics.py` - new
- Reads only: `src/analysis/scene_tagger.py` (`tag_scenes`,
  `make_gemini_generate`, `EMOTIONS`, `NARRATIVE_FUNCTIONS`,
  `MAX_SCENE_CHARS`, `TRUNCATION_MARKER`), `src/parser/moviesum_xml.py`,
  `src/schemas/screenplay.py` (`Emotion`, `NarrativeFunction`, `Scene`)

## Data / contracts

All files are in `data/processed/benchmark/`, which is gitignored like the rest
of `data/processed/`. They are UTF-8 JSONL, one `model_dump_json()` per line,
`\n` line endings.

| File | Record | Written by | Lifecycle |
|---|---|---|---|
| `sample.jsonl` | `BenchmarkScene` | `sample` | written once; never overwritten |
| `labels.jsonl` | `HandLabel` | `label` | appended one line per scene; never rewritten |
| `model_tags.jsonl` | `ModelTag` | `tag` | appended one line per scene; never rewritten |
| `report.md` | text | `report` | regenerated on each run |

**`BenchmarkScene`**

| Field | Type | Rule |
|---|---|---|
| `sample_id` | int | 1..60, unique, draw order |
| `imdb_id` | str | film key |
| `title` | str | |
| `scene_index` | int | `Scene.index` in that film's parse |
| `heading` | str | non-empty |
| `text` | str | full scene text, stored so labels and tags use identical text even if the parser changes later |

**`HandLabel`**

| Field | Type | Rule |
|---|---|---|
| `sample_id` | int | must exist in the sample |
| `emotion` | `Emotion` or `None` | `None` only when skipped |
| `narrative_function` | `NarrativeFunction` or `None` | `None` only when skipped |
| `skipped` | bool | when true, both labels are `None`; when false, both are set |

**`ModelTag`**

`sample_id` (int) plus `emotion`, `intensity`, and `narrative_function`,
copied from the `SceneAnalysis` that 3a's tagger returned. It has the same
types and strictness.

Reading any of these files validates each line. A malformed line, a duplicate
`sample_id`, or an id not in the sample raises `ValueError` naming the file
and line number. Nothing is silently dropped.

**Sampling contract:** `SAMPLE_SIZE = 60` and `SAMPLE_SEED = 3`. One scene per
film, never a headless one. Films are ordered by `imdb_id` before shuffling,
so the sample depends only on the seed and `movies.parquet`.

**Secrets / external calls:** only `tag` calls Gemini, through 3a's adapter.
The key comes from `.env` and is never printed. `sample`, `label`, and
`report` make no network calls.

## Testing

- Test command: `python -m pytest` (configured in `AGENTS.md`). Each step ships
  its tests.
- Tests use temporary parquet/JSONL files, scripted `ask` input with
  captured `show` output, and a fake `generate`. No test calls Gemini, reads
  `.env`, or touches the real `data/processed/benchmark/`.
- The live `tag` run (Step 3) and the user's real labeling are manual. They
  are recorded in the review packet, not tests.

## Notes for the AI

- Keep the benchmark separate: import 3a's public functions and constants and
  don't copy the label lists or definitions. The human must see the same
  definitions and truncation the model gets.
- Labels are hours of human work. Never open `labels.jsonl` in write mode,
  never reorder or rewrite it, and never regenerate `sample.jsonl` over an
  existing one.
- Blind labeling: the labeler must not read `model_tags.jsonl`.
- Sending 60 scenes to Gemini is an external side effect. Ask for approval in
  the current chat before the live `tag` run, and mention that MovieSum
  scripts are research-only copyrighted works.
- The user labels in their own time. Implementation is done without all 60
  labels. The review packet reports `report` on whatever exists, and the
  user can finish labeling before `/complete`.
- No `sklearn`: kappa = (p_o - p_e) / (1 - p_e), with p_e taken from the
  marginal label frequencies of the scored pairs.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":13168,"specSha256":"d32fb23637cabcf0b9269116523e18b2197370137bcadec259e8f572ee730653","branch":"refs/heads/feature/emotion-benchmark","head":"77e4bc81f3cbe0bd49042de0ae8cbf1b6508560e","baseRef":"refs/heads/main","baseCommit":"8523b961bbab8ab8dae8f5db52b726d6188958ba","sourceTree":"a20da87c7e75761805cf3cbd2010de26e5dbf562","landing":"local-merge","absentOptional":[]} -->

## Benchmark results

60 scenes (one per film, seed 3), tagged by `gemini-3.6-flash` and hand-labeled
blind by the user. Generated by `report` on 2026-12-05; the data files are
gitignored, so this is the durable record.

- Sampled: 60
- Labeled: 60
- Skipped: 0
- Not yet labeled: 0
- Not yet tagged: 0

### Emotion

- Scored pairs: 60
- Accuracy: 0.817
- Cohen's kappa: 0.764

| human \ model | anger | disgust | fear | joy | sadness | surprise | neutral |
|---|---|---|---|---|---|---|---|
| anger | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| disgust | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| fear | 0 | 0 | 6 | 0 | 0 | 0 | 1 |
| joy | 0 | 0 | 0 | 8 | 0 | 0 | 1 |
| sadness | 0 | 0 | 1 | 0 | 7 | 0 | 1 |
| surprise | 0 | 0 | 1 | 0 | 0 | 5 | 1 |
| neutral | 0 | 0 | 1 | 2 | 1 | 1 | 18 |

### Narrative function

- Scored pairs: 60
- Accuracy: 0.583
- Cohen's kappa: 0.489

| human \ model | setup | conflict | revelation | decision | action | transition | resolution |
|---|---|---|---|---|---|---|---|
| setup | 7 | 0 | 0 | 1 | 1 | 3 | 0 |
| conflict | 2 | 4 | 1 | 1 | 2 | 1 | 0 |
| revelation | 3 | 1 | 3 | 0 | 0 | 0 | 0 |
| decision | 0 | 0 | 0 | 2 | 0 | 0 | 0 |
| action | 1 | 0 | 0 | 0 | 12 | 3 | 0 |
| transition | 3 | 0 | 0 | 0 | 1 | 5 | 1 |
| resolution | 0 | 0 | 0 | 0 | 0 | 0 | 2 |

## Findings

### 3b/F-01 [P2] closed - Appending to a JSONL file without a trailing newline merges two records

**File:** src/benchmark/emotion_benchmark.py:88
**Found:** 2026-12-05 by /audit independent (scope: current; lens: quality)
**Why it matters:** The spec lets the user edit `labels.jsonl` by hand. Some
editors save without a final newline. `append_record` writes the next record
straight after the last byte, so the old and new labels end up on one line.
Reproduced in a temporary directory: a hand-saved `labels.jsonl` with no final
newline, then one `label` answer, gives
`{...sample_id 1...}{...sample_id 2...}\n`. After that, `label`, `tag` and
`report` all stop with `labels.jsonl:1: invalid HandLabel` until the user
splits the line by hand. No bytes are lost and the failure is loud, but it
corrupts the file that holds hours of human work. `model_tags.jsonl` has the
same risk, and so does a write that is cut off mid-line by a crash.
**Suggested fix:** In `_open_append` or `append_record`, if the file is
non-empty and its last byte is not `\n`, write a `\n` before the first new
record. This keeps the file append-only. Add a test that appends to a file
with no final newline. Nothing current is lost.
**Resolution:** Fixed in Step 5: `_open_append` writes a newline first when
the file is non-empty and does not end with one, then appends as before.
Closed 2026-12-05 by independent review of 77e4bc8: re-examined
`_open_append` and `_last_byte` (src/benchmark/emotion_benchmark.py:93-106).
The check reads only the last byte in binary mode, the file is still opened
only in `"a"` mode with `newline="\n"`, and existing bytes are never
rewritten. Both `cmd_label` and `cmd_tag` go through it, after `read_records`
has validated the existing lines. Tests
`test_label_appends_on_a_new_line_after_hand_edit_without_final_newline`,
`test_tag_appends_on_a_new_line_after_cut_off_file` and
`test_append_after_final_newline_adds_no_blank_line` pass. No new defect
introduced (the only side effect, a lone newline added when the session then
saves nothing, is harmless).

### 3b/F-02 [P3] closed - Labeler truncation re-implements the tagger instead of being checked against it

**File:** src/benchmark/labeler.py:26
**Found:** 2026-12-05 by /audit independent (scope: current; lens: tests)
**Why it matters:** The spec requires that the human sees exactly what the
model sees. `scene_text` copies the cut rule from `build_prompt`
(src/analysis/scene_tagger.py:57-58). `tests/test_labeler.py:94` checks
`scene_text` against the constants, not against `build_prompt`. If 3a ever
changes how it cuts the text (for example the separator), both tests would
still pass while the human and the model see different text.
**Suggested fix:** Add a test that takes a long scene and checks that the
output of `scene_text` appears verbatim in `build_prompt(Scene(...))`. The
copied rule can stay, because `src/analysis/` must not change. Nothing current
is lost.
**Resolution:** Fixed in Step 5: `test_labeler_text_matches_what_the_tagger_sends`
checks that `scene_text` appears verbatim after `SCENE TEXT:` in
`build_prompt`, for a short scene and one over `MAX_SCENE_CHARS`.
Closed 2026-12-05 by independent review of 77e4bc8: the assertion
(tests/test_labeler.py:116-119) anchors on the `SCENE TEXT:` line plus the
trailing newline that `build_prompt` emits, so any change to 3a's cut length,
separator or marker makes it fail. It calls the real `build_prompt`, not a
copy. `git diff 8523b96..77e4bc8 -- src/analysis src/parser` is empty. Test
passes.

## Independent review

**Status:** passed
**Target commit:** 77e4bc81f3cbe0bd49042de0ae8cbf1b6508560e
**Base commit:** 8523b961bbab8ab8dae8f5db52b726d6188958ba
**Base ref:** main
**Spec hash:** d32fb23637cabcf0b9269116523e18b2197370137bcadec259e8f572ee730653
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-05T13:56:59Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-05T13:58:32Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Commands

- `git rev-parse HEAD`: pass (equals Target commit)
- `git merge-base main HEAD`: pass (equals Base commit)
- `sha256sum blueprint/context/current-feature.md`: pass (equals Spec hash)
- `git status --porcelain --untracked-files=all`: pass (only blueprint/context/review.md differed before review)
- `git diff 8523b96..77e4bc8 -- src/analysis src/parser`: pass (empty)
- `.venv/Scripts/python.exe -m pytest`: pass (196 passed)

### Evidence

- Reviewed the full 8523b96..77e4bc8 delta: src/benchmark/{__init__,emotion_benchmark,labeler,metrics}.py, src/schemas/benchmark.py, tests/test_{emotion_benchmark,labeler,metrics}.py, and the spec, against src/analysis/scene_tagger.py and src/schemas/screenplay.py.
- Data-loss rules hold: sample.jsonl is written with mode "x" after an exists check; labels.jsonl and model_tags.jsonl are opened only in append mode after full validation; report.md is the only file replaced.
- Blind labeling holds: labeler.py and cmd_label never reference model_tags.jsonl (test_labeler_never_reads_model_tags).
- Tag path: missing key fails before any request; non-TaggingError errors stop the run with prior tags flushed; tests use fake generate and fake sleep, no network.
- Temp-dir probe reproduced F-03 (U+2028/U+2029/U+0085 in scene text breaks read_records); read-only scan of real data found 0 affected scripts and the existing sample, labels and tags all load.
- F-01 and F-02 re-examined against the repaired code and closed.

### Findings

- F-01 [P2] closed
- F-02 [P3] closed
- F-03 [P3] open - read_records splits on Unicode line separators (latent, not reachable with current data)
- F-04 [P3] open - section-divider comments violate coding standards

### Remaining risk

- No lint, format, or typecheck command is configured, so those signals are unavailable.
- Check was not required and not run; the live `tag` run and real labeling were not re-verified (manual, network-backed).
- F-03 would block `label`, `tag` and `report` if a future redrawn sample contained a Unicode line separator.

## Try it now

From the repo root (no API call; it rereads the benchmark files and
regenerates `data/processed/benchmark/report.md`):

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark report
```

Expected: Labeled 60, Not yet tagged 0, emotion accuracy 0.817 / kappa 0.764,
narrative function accuracy 0.583 / kappa 0.489, and both confusion tables.
