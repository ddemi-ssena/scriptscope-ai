# Feature: Arc summary and norms

**From build-plan:** feature 12a
**Build attempt:** 1

**Branch:** feature/arc-summary-and-norms
**Status:** verified

## Goal

The coverage report shows a dataset film's emotion curve, but only on its own:
nothing says whether its arc looks like those of highly rated films. 11b is
filling a tagged corpus, with ~30 evenly spaced scenes for each of 149 films.
This feature turns a tagged film's scenes into a few arc numbers, builds
reference values for them from tagged highly rated films, and shows a tagged
dataset film's arc against those values, in the same "low / typical / high"
form the structural comparisons use.

The corpus is still filling (18 films were tagged on 2026-12-13). The code
works with whatever is tagged, the report names how many films the arc norms
come from, and `norms build` is run again as the corpus grows.

## In scope

- **Arc summary** (`arc_features(curves)` in a new `src/analysis/arc.py`):
  - **Positions.** A tagged scene's position is its place among all of the
    film's headed scenes, scaled to 0..1. This position, not its place among
    the tagged scenes, is what makes the numbers fair for subsampled films.
  - **Valence per third.**
    - `valence_beginning`, `valence_middle`, `valence_end`: the mean valence of
      the tagged scenes at positions < 1/3, < 2/3, and the rest.
    - Valence is the existing `curves` valence (joy +, anger / fear / sadness /
      disgust -, surprise / neutral 0).
  - **Ending shift.** `ending_shift` is `valence_end - valence_middle`. Positive
    means the film ends brighter than its middle.
  - **Turning points.** `turning_points` is the number of sign changes in the
    5-scene rolling mean of valence over the tagged scenes in order. Zero means
    are skipped, so a run of neutral scenes is not a turn.
  - **Emotion diversity.** `emotion_diversity` is the Shannon entropy of the
    tagged emotions divided by log 7. It runs from 0 (one emotion) to 1 (all
    seven equally).
  - **Narrative-function shares.** `<function>_share` is the share of tagged
    scenes with each of the seven narrative functions.
  - **When there is no arc.** `None` is returned when fewer than 20 scenes are
    tagged, or when the tags do not span the film: the first tagged position
    is above 0.1, or the last is below 0.9.
- **Arc norms** (`src/report/norms.py`):
  - `build` also computes `arc_features` for every high-tier film whose
    `data/processed/scene_analysis/<imdb_id>.jsonl` gives an arc.
  - It stores their sorted values under the same `features` map, plus
    `arc_films` (the count).
  - Films with tags but no arc are counted in `arc_skipped`.
  - No tagged high-tier film means no arc keys, and `arc_films: 0`.
  - The printed summary names both counts.
- **Report** (`src/report/coverage.py`):
  - When a dataset film has an arc and the norms have arc values, it gets
    `arc_comparisons` (the existing `FeatureComparison` list, through the
    existing `compare`).
  - Below 30 arc films, a caveat says the arc norms come from only N highly
    rated films.
  - When there is no comparison, `skipped["arc"]` says why:
    - an uploaded file, where tagging runs only on dataset films;
    - no tags, which defers to the emotion section's message;
    - too few or unspread tags, naming 20 and the spread rule;
    - no arc norms, naming `python -m src.analysis.corpus tag` and then
      `python -m src.report.norms build`.
  - `CoverageReport.arc_comparisons` defaults to an empty list, so saved
    reports still load.
- **Rendering:**
  - Markdown (`render.py`) and the web UI (`index.html`) show an "Emotion arc
    compared with highly rated films" table in the Emotion section. It uses
    the same columns as the structural table.
  - Each number has a label and a format: valence with a sign and 2 decimals,
    diversity with 2 decimals, turning points as an integer, shares as
    percentages. Both `LABELS` in `norms.py` and `featureLabel` /
    `featureValue` in the UI get the new entries.
- **Assessment facts:** `assessment.py` passes `arc_comparisons` to the model
  with the same `comparison_line` it uses for the structural comparisons.

## Out of scope

- Arc sentences in RAG notes (12b).
- Reception baseline changes (12c was dropped).
- Tagging uploaded drafts, or changing what the emotion section already shows
  (`valence_thirds`, the partial-tag caveat).
- New charts. The existing curves PNG stays as it is.
- Tagging more corpus films from the agent; the user runs `corpus tag` daily.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/arc-summary-and-norms`.

## Build steps

- [x] **1. Arc summary.** Add `src/analysis/arc.py` with `ARC_FEATURES`,
  `MIN_ARC_SCENES = 20`, and `arc_features(curves) -> dict[str, float] | None`
  as specified.

  **Done when:** `tests/test_arc.py` shows:
  - thirds use position among all headed scenes, so a 30-of-150 subsample
    gives the same thirds as the full film for a flat-per-third arc;
  - `ending_shift`, turning points with zero means skipped, and diversity are
    0 for one emotion and 1 for an even spread;
  - the shares sum to 1;
  - `None` comes back for 19 tagged scenes and for tags covering only the
    first half.

- [x] **2. Arc norms.** `build_norms` adds the arc values, `arc_films` and
  `arc_skipped`. It reads tags with the existing `read_analyses`; an invalid
  tag file stops the build with its path. `main` prints the counts.

  **Done when:** `tests/test_report_norms.py` shows:
  - a tagged high-tier film adds arc values;
  - a tagged low-tier film does not;
  - a film with too few tags counts in `arc_skipped`;
  - no tags gives `arc_films: 0` and no arc keys;
  - the structural norms are unchanged.

- [x] **3. Report, rendering and assessment.**
  - Add `arc_comparisons` to the report.
  - Add the skipped reasons and the small-norms caveat.
  - Add the markdown and web tables, the labels and formats, and the
    assessment lines.

  **Done when** tests in `tests/test_report_coverage.py`,
  `tests/test_report_render.py` and `tests/test_report_assessment.py` show:
  - a tagged dataset film with arc norms gets the table;
  - each of the four skip reasons appears in its case;
  - the caveat names N when N < 30;
  - a report JSON without `arc_comparisons` still loads;
  - the assessment prompt includes the arc lines.

  `python -m pytest` is green.

- [x] **4. Real run.**
  - Run `python -m src.report.norms build`.
  - Run `python -m src.report.coverage report <tagged corpus film> --no-llm`
    for one high-tier and one low-tier corpus film.
  - Record in `## Results`: `arc_films`, `arc_skipped`, each film's arc table,
    and one sentence on whether the differences look plausible.
  - Open one report in the demo UI. The user starts `python -m src.web.app`;
    the agent does not start the server. Check that the arc table renders.

  **Done when:** both reports show the arc table with the small-norms caveat,
  and Results holds the numbers.

## Files / areas

- `src/analysis/arc.py` (new), `tests/test_arc.py` (new)
- `src/report/norms.py`: arc values in `build_norms`, `LABELS`, `format_value`
- `src/schemas/coverage.py`: `CoverageReport.arc_comparisons`
- `src/report/coverage.py`, `src/report/render.py`, `src/report/assessment.py`
- `src/web/static/index.html`: arc table, labels and formats
- the matching tests under `tests/`

## Data / contracts

- `data/processed/reports/norms.json` (gitignored):
  - it gains the arc keys in `features`, plus `arc_films` and `arc_skipped`
    (ints);
  - existing keys are unchanged;
  - an old `norms.json` without arc keys means "no arc norms" (the
    `skipped["arc"]` reason), not an error.
- `CoverageReport.arc_comparisons: list[FeatureComparison] = []`.
- Arc numbers are computed only from saved tags. Nothing here calls an LLM or
  the network.

## Testing

- Unit tests with small fake curves, fake norms and fake tag files under
  `python -m pytest`; none needs Gemini, Ollama or the real dataset.
- The real norms build and two reports are evidence in Results; the web table
  is a manual check in the user's browser.
- Baseline: `python -m pytest` gave 476 passed after the 11b merge.

## Notes for the AI

- The definitions above (thirds, rolling window 5, entropy over 7 emotions,
  minimum 20 scenes, the 0.1 / 0.9 span) are this spec's choices, made to be
  simple and explainable. Keep them as named constants so a later change is
  one line.
- 8MM has 282 tagged scenes; it gets an arc too, but it is in the high tier
  only if its `vote_average` is at the cut. Do not special-case it.
- Narrative function agreement is moderate (benchmark κ ≈ 0.5). The report's
  existing benchmark note covers it; do not add more hedging here.
- Untracked `draft.txt` in the repo root is the user's; leave it alone. The
  build-plan split (12a / 12b, 12c dropped) and the overview update belong in
  this feature's commit.

## Results

Run on 2026-12-13, with 18 corpus films tagged.

- **Norms build:** `python -m src.report.norms build` covers 503 highly rated
  films (vote_average >= 7.300) for the structural values. `arc_films` is 7 and
  `arc_skipped` is 0. The 7 are the tagged high-tier films: John Wick, Harold
  and Maude, Shaun of the Dead, Mass, American History X, JFK and Les
  Misérables.
- **Reports** (`report <id> --no-llm`): both show the arc table and the caveat
  "...from only 7 highly rated films...".

  | Number | American History X (high, 8.3) | The Bounty Hunter (low, 5.9) | typical range |
  |---|---|---|---|
  | valence, first third | -0.33 (typical) | -0.31 (typical) | -0.35 to -0.10 |
  | valence, middle third | -0.59 (low) | -0.45 (low) | -0.31 to -0.21 |
  | valence, last third | -0.48 (typical) | -0.19 (typical) | -0.42 to -0.19 |
  | ending shift | +0.11 (high) | +0.26 (high) | -0.26 to +0.06 |
  | turning points | 0 (typical) | 0 (typical) | 0-2 |
  | emotion diversity | 0.84 (typical) | 0.76 (typical) | 0.75-0.86 |
  | setup / action / transition | 17% / 20% / 30% | 7% (low) / 40% (high) / 23% (low) | 17-27% / 7-18% / 27-42% |

- **Plausibility:** the differences point the right way. The comedy-action
  Bounty Hunter has twice the action share, less setup and a brighter ending
  than American History X. With only 7 reference films, though, the labels
  are coarse: 79th percentile still reads "typical".
- **Turning points:** 0 for both films. With a 5-scene window over ~30 tagged
  scenes, mostly negative valence rarely changes sign. The number may say
  little until the window or the threshold is tuned; this is a candidate
  change for later, once the corpus is full.
- **Fix found by the real run:** ranges of signed values rendered as
  `-0.35--0.10`. `format_range` now writes "-0.35 to -0.10" in the markdown,
  the assessment prompt and the UI; a test covers it.
- **Web UI check:** the user started `python -m src.web.app`, opened the
  tt0120586 report and confirmed that the arc table renders under Emotion.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":11179,"specSha256":"f1bcce7a78cb0c7ccf61d081067e43db3593af9958d479a8cde0d26e0dda71d2","branch":"refs/heads/feature/arc-summary-and-norms","head":"dc0304bb26c19093f46d2cf9e956b67b1010cb1d","baseRef":"refs/heads/main","baseCommit":"dc0304bb26c19093f46d2cf9e956b67b1010cb1d","sourceTree":"7787edcf6526732784065a8e073dfe697870bbea","landing":"local-merge","absentOptional":[]} -->

## Try it now

Make a report for a tagged corpus film (no LLM call):

```powershell
python -m src.report.coverage report tt0120586 --no-llm
```

Open `data/processed/reports/tt0120586/report.md`. Under Emotion there is a
"### Emotion arc compared with highly rated films" table. With the norms built
on 2026-12-13 it holds the row
"| valence, middle third | -0.59 | 7 | -0.31 to -0.21 | low |", and Caveats says
the arc values come "from only 7 highly rated films". As the corpus fills, run
`python -m src.report.norms build` again; the numbers and the count will change.
