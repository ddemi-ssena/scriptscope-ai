# Feature: Corpus tagging

**From build-plan:** feature 11b
**Build attempt:** 1

**Branch:** feature/corpus-tagging
**Status:** verified

## Goal

Emotion data exists for one film only (8MM), so the norms, the RAG notes and
the reception model cannot use the emotion arc (Feature 12). This feature
draws a tier-balanced sample of 150 dataset films and tags ~30 evenly spaced
scenes of each one with Gemini, several scenes per request, on the free tier.
The run stops cleanly when the daily quota is used up and resumes the next
day, so the whole corpus fills over ~2-3 weeks with no cost.

Backend choice: 11c showed local `qwen2.5:14b` below the agreed bar (emotion
κ 0.515 < 0.6). Batched Gemini (κ 0.646) is the backend. The user chose the
free tier with scene subsampling, and 50 films per tier drawn from all splits.

## In scope

- **Sample (`corpus sample`)**
  - Tier cuts are `tier_cuts` of the train split's `vote_average`, the same
    cuts the reception baseline uses (`src/reception/baseline.py`). Every film
    gets its tier from `assign_tier`.
  - 50 films per tier, 150 in all. Within each tier, the films are spread
    over train / validation / test in proportion to that tier's split sizes
    (largest-remainder rounding), drawn at random with a fixed seed.
  - Films are stored in round-robin tier order (high, medium, low, high, ...),
    so a partial run stays balanced.
  - Written once to `data/processed/corpus/sample.json`. A second `sample`
    refuses to replace it unless `--overwrite` is given.
- **Scene choice:** each film's headed scenes (front matter dropped, as the
  tagger does), 30 of them evenly spaced from the first to the last. A film
  with 30 or fewer headed scenes is tagged whole. A film with no headed scenes
  is skipped and reported.
- **Tagging (`corpus tag`)**
  - Gemini only, `--batch N` (default 15, the size used for the 8MM batch
    run; 1-`MAX_BATCH_SIZE`).
  - Tags go to the existing per-film files,
    `data/processed/scene_analysis/<imdb_id>.jsonl`, appended one line per
    scene. Curves and the report already read these files.
  - A chosen scene that is already in the file is not tagged again. So an
    interrupted run, or a film that is already fully tagged (8MM), costs no
    requests.
  - `--films N` tags at most N films that still have untagged chosen scenes,
    for a small first check.
  - Daily quota or exhausted retries (`GeminiStopped`): print what was saved
    and how many films are complete, print the stop message, exit 1. The
    same command resumes.
  - A scene that fails to parse (`TaggingError`) is listed and left untagged.
    The next run retries it.
  - A missing `sample.json` or `movies.parquet` gives a message that names
    the command to run first.
- **Status (`corpus status`):** films complete / partial / not started per
  tier, scenes tagged out of chosen, and the estimated requests left. No
  request is sent.
- **Shared write path:** the append-and-flush writer in `scene_tagger.main` is
  moved into one helper that both `scene_tagger.main` and `corpus tag` use.
  Behaviour of `scene_tagger` does not change.
- One real check: `sample`, then `tag --films 2` (about 4 requests), then
  `status`. Record the numbers in Results.

## Out of scope

- Tagging the remaining ~148 films. The user runs `corpus tag` daily; this
  feature completes once the tooling works on real films (see Notes).
- Arc features, norms, RAG notes or reception retraining (Feature 12).
- Ollama or paid-tier options, more than one API key, or raising
  `MAX_BATCH_SIZE`.
- Curves or reports for corpus films; whether curves need a change for
  subsampled films is a Feature 12 question.
- Changing tier cuts, the prompt or the benchmark.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/corpus-tagging`.

## Build steps

- [x] **1. Sample and scene choice.**
  - Add `CorpusFilm` (imdb_id, title, split, tier, vote_average) and
    `CorpusSample` (seed, per_tier, scenes_per_film, cuts, films) to
    `src/schemas/corpus.py`.
  - In a new `src/analysis/corpus.py`, add `draw_corpus_sample(movies,
    per_tier, seed)` and `spread_scenes(scenes, count)`. Add the `sample`
    command (`--per-tier`, default 50; `--seed`, default 0; `--overwrite`).

  **Done when:** tests in `tests/test_corpus.py` (small fake DataFrames)
  show:
  - cuts come from train only;
  - each tier gets `per_tier` films with the proportional split counts;
  - the same seed gives the same sample;
  - the order is round-robin by tier;
  - a tier with too few films fails with a clear message;
  - `spread_scenes` keeps first and last, returns exactly `count`, and returns
    every scene when there are fewer;
  - a second `sample` without `--overwrite` is refused.

- [x] **2. Shared writer.** Move the append/flush/newline-repair writer from
  `scene_tagger.main` into a helper in `src/analysis/scene_tagger.py`, used
  by `main`.

  **Done when:** the existing `tests/test_scene_tagger.py` tests pass
  unchanged.

- [x] **3. `tag` and `status`.**
  - `corpus tag` loops the sample in order, skips already tagged chosen
    scenes, and tags the rest with the shared writer and `tag_scenes`.
  - It handles `GeminiStopped`, `TaggingError` failures, `--films` and the
    missing-file messages as in scope.
  - `corpus status` prints the per-tier summary.

  **Done when:** tests with a fake `generate` show:
  - only the chosen scenes are sent;
  - a resume sends nothing for saved scenes;
  - a fully tagged film costs no request;
  - `--films 1` stops after one film;
  - a fake `GeminiStopped` after the first batch keeps that batch on disk
    and exits 1 with the message;
  - a failed scene is listed and retried on the next run;
  - `status` counts complete / partial / not started.

  `python -m pytest` is green.

- [x] **4. Real run and record.** Run `python -m src.analysis.corpus sample`,
  then `tag --films 2`, then `status`. Add to `## Results`:
  - the tier cuts;
  - the per-tier split counts;
  - the requests used per film;
  - the measured estimate of requests and days for all 150 films.

  Add the commands to the README run list.

  **Done when:** `sample.json` holds 150 films, two films have 30 tagged
  scenes each (or all of their scenes), `status` agrees, and Results holds the
  numbers.

## Files / areas

- `src/schemas/corpus.py` (new): `CorpusFilm`, `CorpusSample`
- `src/analysis/corpus.py` (new): sample, scene choice, `tag`, `status` CLI
- `src/analysis/scene_tagger.py`: shared writer helper
- `tests/test_corpus.py` (new); `tests/test_scene_tagger.py` unchanged
- `README.md`: run commands

## Data / contracts

- `data/processed/corpus/sample.json` (gitignored with `data/processed/*`):
  - one `CorpusSample` as JSON, UTF-8;
  - it holds `seed`, `per_tier`, `scenes_per_film` (30), the two `cuts`, and
    `films` in tagging order;
  - written once, replaced only with `--overwrite`.
- Per-film tags keep the existing `SceneAnalysis` JSONL format and file name.
  A corpus film's file holds only its chosen scenes. A later full
  `scene_tagger --resume --all` run fills in the rest without conflict.
- No new dependency. Scene text goes to Gemini, as the existing tagger already
  does; `GEMINI_API_KEY` comes from `.env` through the existing
  `make_gemini_generate`.

## Testing

- Unit tests with fake DataFrames and a fake `generate` under `python -m
  pytest`; no test calls Gemini or reads the real dataset.
- The real two-film run is evidence recorded in Results, not a test.
- Baseline: `python -m pytest` gave 454 passed on this tree (run after the
  11c merge).

## Notes for the AI

- Request estimate: 30 scenes at `--batch 15` is 2 requests per film, more when
  a batch passes `MAX_BATCH_CHARS` (40,000). 150 films is ~300+ requests, about
  15+ days at 20 a day. Report what is measured.
- Completion: the full 150-film run takes weeks of daily quota. This feature
  lands the tooling plus the first verified films. The run then continues
  outside the workflow, and Feature 12 starts when enough films are tagged.
- Each `tag` run spends real quota. In step 4, run only `--films 2`. Never loop
  the full corpus from the agent.
- Untracked `draft.txt` in the repo root is the user's; leave it alone.
- Seeded randomness: `random.Random(seed)` over a sorted id list, so the
  sample does not depend on DataFrame order.

## Results

Run on 2026-12-13 with the real dataset and the free Gemini tier.

- **Tier cuts** (train `vote_average`): low < 6.647 <= medium < 7.307 <= high.
- **Sample** (`sample.json`, seed 0, 150 films):

  | tier | train | validation | test |
  |---|---|---|---|
  | high | 40 | 4 | 6 |
  | medium | 40 | 6 | 4 |
  | low | 41 | 5 | 4 |

- **Skipped:** one film, *All the President's Men* (tt0074119, high, train),
  has no headed scenes in its MovieSum XML, so 149 films are taggable and the
  high tier has 49.
- **Short films:** a few films parse into very few headed scenes (1, 2, 3, 14,
  15...). They are tagged whole, as specified. Their arcs will be thin;
  Feature 12 should set a minimum scene count.
- **Chosen:** 4,354 scenes in all, not 4,470, because of those short films.
- **Two-film run** (`tag --films 2`, `--batch 15`):
  - *John Wick* (high) and *Ocean's Eight* (medium) each got 30 of 30 scenes
    tagged, in 2 requests per film (4 in all), in 21 s;
  - `status` agrees: 2 complete, 60 of 4,354 scenes tagged.
- **Estimate:** 296 requests left at `--batch 15`, about 15 days at 20 a day.
  The user runs `python -m src.analysis.corpus tag` once a day. A run stops at
  the quota with exit 1, and the next day's run resumes.
- **Bug found by the real run:** `curves.headed_scenes` raises on a film with
  no headed scenes. The corpus module now filters headed scenes itself, so the
  film is skipped and reported. A test covers this.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":9994,"specSha256":"a1e66526fe52dc6ca710d373525856a9be908842d49a6bf7e84dc3d66cbaad11","branch":"refs/heads/feature/corpus-tagging","head":"e5510ea44ed3795057711f377b499c1170968d24","baseRef":"refs/heads/main","baseCommit":"e5510ea44ed3795057711f377b499c1170968d24","sourceTree":"00aa0b9c1b66da4783606b6c0d6d987c9f1c95ff","landing":"local-merge","absentOptional":[]} -->

## Try it now

Check corpus progress (sends no request):

```powershell
python -m src.analysis.corpus status
```

Expected right after this feature: high and medium each show 1 complete film,
`Films complete: 2 of 149 (1 skipped: no headed scenes)`,
`Scenes tagged: 60 of 4354 chosen` and `Requests left at --batch 15: 296`.
Run `python -m src.analysis.corpus tag` once a day to continue; it stops at
the free quota with exit 1 and resumes the next day.
