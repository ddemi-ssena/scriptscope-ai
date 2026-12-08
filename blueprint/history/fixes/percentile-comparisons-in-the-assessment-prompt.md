# Fix: Percentile comparisons in the assessment prompt

**Type:** Fix
**Status:** verified
**Branch:** `fix/percentile-comparisons-in-the-assessment-prompt`

## The problem

The local model's assessment (Feature 7) sees raw numbers with nothing to
compare them to.

- On 8MM it called 44% short scenes "high" and density 0.13 "low", and it
  advised making the network denser and letting no single character dominate.
- That advice doesn't fit a single-protagonist thriller with 27 speaking
  characters.
- The model has no idea what is typical, so its "high" and "low" are guesses.
- The reader can't check them either: the report shows no reference values.

## The fix

Compare each script number with the same number for the **highly rated
films**: those at or above the reception high-tier cut, `vote_average >= 7.30`
(about 513 films, the same set the RAG store indexes). Show the comparison in
the report and give it to the model.

- **Reference values, built once** (`src/report/norms.py`):
  - `python -m src.report.norms build` parses each highly rated film's
    script, computes `script_features`, and writes
    `data/processed/reports/norms.json`:
    `{"films": n, "vote_average_cut": 7.3, "features": {name: [sorted values]}}`.
    Films with no headed scenes are skipped and counted.
  - The cut comes from the reception `meta.json`. A missing file raises
    `FileNotFoundError` pointing to `python -m src.reception.baseline train`;
    a missing dataset points to `src.data_prep.merge`.
- **Comparison (pure):**
  - `percentile(values, x)` is the mid-rank percentile 0–100: the share
    below, plus half the share equal.
  - `compare(features, norms, names)` returns `FeatureComparison` entries:
    - `feature`, `value`, `percentile`, and the reference `p25` and `p75`;
    - a `label`: `low` below the 20th percentile, `high` above the 80th,
      otherwise `typical`.
- **Which numbers are compared:**
  - dataset films: scene count, median scene words, short and long scene
    share, interior share, night share, dialogue scene share, speeches per
    scene, speaking characters, top speaker share, network density;
  - plain-text files: only the first six, because dialogue and character
    numbers are zero without cues.
- **Report:**
  - `CoverageReport` gains `comparisons: list[FeatureComparison]`, default
    empty, so older `report.json` files still load.
  - When `norms.json` is missing, `skipped["comparisons"]` names the build
    command and the rest of the report is unchanged.
- **Shown to the reader:**
  - a "Compared with highly rated films" table after Overview in
    `report.md`, and the same table in the web page;
  - columns: number, this script, percentile, typical range (p25–p75), label.
- **Prompt:**
  - one line per comparison, for example "short_scene_share 44% (65th
    percentile; typical 30–52%; typical)";
  - new instructions:
    - call a number high or low only when its label says so;
    - a typical value is not a weakness;
    - a single lead with a large share of speeches is normal for many genres.
- **Must not break:**
  - every existing section, the `--no-llm` path, and the web API shape;
  - the assessment still never sees the title, summary or scene text.

## Build steps

- [x] **Step 1 - Norms and comparison**
  - `src/report/norms.py`: `build_norms`, `percentile`, `compare`,
    `load_norms` and `main`.
  - `FeatureComparison` in `src/schemas/coverage.py` and the
    `comparisons` field.
  - Tests in `tests/test_report_norms.py`:
    - percentile edge cases (below all, above all, ties);
    - label thresholds;
    - file input leaves out the dialogue and character numbers;
    - `build_norms` on a tiny parquet: the cut, a skipped headless film, and
      sorted values;
    - the two missing-file errors.

  *Done when:* those tests pass.

- [x] **Step 2 - Report, prompt and page**
  - `run_report` loads the norms (or records the skip) and fills
    `comparisons`.
  - `facts_text` adds the comparison lines and the instructions.
  - `render_markdown` and `index.html` add the table.
  - Tests:
    - the prompt contains comparison lines and the new instruction, and
      still no title;
    - markdown has the table, or the skip reason;
    - a coverage run with and without `norms.json`;
    - an old report JSON without `comparisons` still validates.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.report.norms build` writes `norms.json` for about 513
    films;
  - `python -m src.report.coverage report tt0134273` shows the table, and
    its assessment calls numbers high or low only in line with the labels.

## Verify

- `python -m pytest`.
- `python -m src.report.norms build`, then
  `python -m src.report.coverage report tt0134273 --no-llm`: the table lists
  the 11 numbers with percentiles.
- The same command with the local model (about 3 minutes): read the
  Assessment and check that every "high" or "low" matches a `high` or `low`
  label in the table.
- The web page (`python -m src.web.app`, dataset `tt0134273`) shows the
  table.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":5068,"specSha256":"d42306eaab26fc8e1384f5ff244477c9fdbb2c9ca85f7e8cc3189dc05611d496","branch":"refs/heads/fix/percentile-comparisons-in-the-assessment-prompt","head":"c984d868d32e859b74f1ba3c3b3d1df7e22abbe1","baseRef":"refs/heads/main","baseCommit":"c984d868d32e859b74f1ba3c3b3d1df7e22abbe1","sourceTree":"2e2d0b9fcccf722bb27ad2aedf31d3fd12564dcb","landing":"local-merge","absentOptional":[]} -->

## Results

Checked on 2026-12-08:

- `python -m pytest`: 360 passed.
- `python -m src.report.norms build`: 503 films with vote_average >= 7.300,
  skipped 10 (no headed scenes); about 7 s. The spec estimated about 513.
- `python -m src.report.coverage report tt0134273 --no-llm`: the table lists
  all 11 numbers. 8MM: scenes 282 (95th, high), median scene words 59 (low),
  short scenes 44% (high), night scenes 38% (high), scenes with dialogue 40%
  (low), speeches per scene 2.9 (low), speaking characters 27 (low), top
  speaker 45% (high), network density 0.13 (54th, typical).
- Same command with `llama3.1:8b`: every "high" or "low" in the assessment
  matches its label (short scenes, night scenes, scene count high; dialogue
  scenes, median scene words, speaking characters low). Density, called "low"
  before the fix, is no longer criticised. Remaining weakness: it calls the
  top speaker's 45% "typical for many genres" while the label is high, and
  the suggestions stay generic.
- Web page: the user first saw an empty table because the server process
  predated the change (the report it wrote had no `comparisons` field). Added
  a "made before comparisons existed" note for such reports in the page and
  markdown; the user then asked to complete.

## Try it now

From the repo root:

```powershell
.\.venv\Scripts\python.exe -m src.report.norms build
.\.venv\Scripts\python.exe -m src.report.coverage report tt0134273 --no-llm
```

1. The first command prints about 503 films. The second writes
   `data/processed/reports/tt0134273/report.md`; open it and find
   "Compared with highly rated films" after Overview, with 11 rows.
2. Restart the demo server (`.\.venv\Scripts\python.exe -m src.web.app`), analyse dataset film
   `tt0134273` at http://127.0.0.1:8000: the same table appears below
   Overview. An uploaded `.txt` script shows only the 6 structure rows.
