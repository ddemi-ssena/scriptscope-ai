# Feature: Dataset merge & cleaning

**From build-plan:** feature 1
**Build attempt:** 1
**Status:** verified
**Branch:** `feature/dataset-merge-cleaning`

## Goal

Join the MovieSum screenplays with TMDB metadata into one clean table of about
1,400-1,500 films, saved to `data/processed/movies.parquet`. Later features
(parser runs, reception baseline, RAG) read this file instead of the raw dumps.

## In scope

- Cleaning helpers for both raw sources (de-duplication, title/year extraction,
  budget/revenue `0` -> missing, list-text parsing).
- `merge_moviesum_tmdb` in `src/data_prep/merge.py`: exact normalized title +
  year match, then a ±1 year fallback, keyed by MovieSum `imdb_id`.
- Optional dataset fields on `MovieMeta`, and a `MovieMeta` check of every
  output row.
- A command, `python -m src.data_prep.merge`, that reads `data/raw/`, writes
  `data/processed/movies.parquet`, and prints a match report.
- `pyarrow` added to `requirements.txt` (pandas needs it for parquet; it is
  installed today only as a side effect of `datasets`).
- Unit tests in `tests/test_merge.py`.

## Out of scope

- Inflation adjustment or currency conversion of budgets (open for Feature 5).
- Reception-tier labels (Feature 5).
- Parsing MovieSum's XML-tagged `script` text into scenes (Feature 2). The
  script text is carried through unchanged.
- Calling the TMDB API or downloading data; `data/download_dataset.py` is not
  changed.
- Fuzzy title matching beyond normalization (e.g. edit distance, aliases).

## Build loop

`workflow.stepReview` is `feature`: build all steps, then produce one review
packet. `workflow.checkpointCommits` is `disabled`, so there are no checkpoint
commits; `/complete` makes the final feature commit. Never accept a review
packet you have not read; split any diff too large to review.

## Build steps

- [x] **Step 1 - MovieMeta fields** - add optional `imdb_id: str | None`,
  `budget: int | None`, `revenue: int | None`, `vote_average: float | None`,
  `vote_count: int | None` to `MovieMeta` (all default `None`). Move
  `test_normalize_title` from `tests/test_scene_parser.py` to a new
  `tests/test_merge.py`. Add `pyarrow` to `requirements.txt` (moved here
  from Step 5 at the user's request). *Done when:* a `MovieMeta(title="X")` with none of the
  new fields still validates (tested), and `python -m pytest` passes.
- [x] **Step 2 - List parsing helper** - `parse_list(value: object) ->
  list[str] | None` in `merge.py`:
  - a real `list`/`tuple` (or the array pandas/pyarrow may hand back) -> list
    of `str(item)`;
  - a string holding a Python/JSON list literal, e.g. `"['Action', 'Drama']"`,
    -> parsed with `ast.literal_eval`, items converted to `str`;
  - `"[]"` -> `[]`;
  - `None`, NaN, numbers, other non-string types, malformed text
    (`"['Action'"`, `"Action"`, `"{'a': 1}"`, very deep nesting) -> `None`
    (meaning "unparseable"); it never raises. Catch `ValueError`,
    `SyntaxError`, `TypeError`, `MemoryError`, and `RecursionError` from
    `literal_eval`.
  The caller turns `None` into `[]` in the output and counts it in the report
  (coding standards: skip and count, never drop silently).
  *Done when:* tests cover each case above and pass.
- [x] **Step 3 - Cleaning helpers** -
  - `clean_tmdb(df) -> tuple[pd.DataFrame, dict[str, int]]`: drop exact
    duplicate rows, then duplicate `id`s (keep first); add `year` from
    `release_date` (unparseable or empty -> missing); `budget`/`revenue` `0`
    -> missing (nullable `Int64`); parse `genres`, `cast`,
    `production_companies`, `production_countries` with `parse_list`; add
    `title_key = normalize_title(title)`. Rows whose title is missing, empty,
    or normalizes to an empty `title_key` (e.g. `"!!!"`) are dropped and
    counted, so an empty key can never match. Counts: duplicates dropped,
    rows without a title, rows without a year, malformed list cells.
  - `clean_moviesum(df) -> tuple[pd.DataFrame, dict[str, int]]`: split
    `movie_name` on the **last** `_` into `title` and a 4-digit `year`; rows
    that don't fit, or whose title normalizes to an empty `title_key`, are
    skipped and counted; add `title_key`. Keeps
    `imdb_id`, `script`, `summary`, and `split`.
  *Done when:* tests on small hand-built tables check each rule and count.
- [x] **Step 4 - Merge** - `merge_moviesum_tmdb(moviesum, tmdb) ->
  tuple[pd.DataFrame, dict[str, int]]`, taking the cleaned tables:
  1. Exact: same `title_key` and `year`. A MovieSum row with exactly one TMDB
     candidate gets `match_method = "exact"`.
  2. Fallback, only for rows with no exact candidate: same `title_key`, TMDB
     year within ±1 -> `match_method = "year_pm1"`.
  3. A row with more than one distinct TMDB `id` at the stage where it
     matched is dropped and counted as `ambiguous` (no guessing).
  4. Rows with no candidate are excluded and counted as `unmatched`.
  5. De-duplicate on `imdb_id` **after** matching: prefer `exact` over
     `year_pm1`, then the original row order. Count the rows removed.
  Column collisions are avoided by selecting columns explicitly before
  joining; only `title_key` is shared. TMDB `id` -> `tmdb_id`, TMDB `year`
  -> `tmdb_year` (matching only, not output). Output `title` is the TMDB
  title and `year` is the MovieSum year; the MovieSum title is not kept. No
  `_x`/`_y` suffixed columns appear.
  Output: one row per `imdb_id`, columns in the Data / contracts section.
  Every output row must validate as `MovieMeta`; a failure raises with the
  `imdb_id` in the message.
  *Done when:* tests cover exact, ±1 fallback, exact preferred over fallback,
  ambiguous dropped, unmatched excluded, `imdb_id` de-duplication, and the
  report counts.
- [x] **Step 5 - Command** - `main()` plus `if __name__ == "__main__":` in
  `merge.py`: read the three `moviesum_*.parquet` files (adding a `split`
  column from the file name) and `tmdb_train.parquet`, clean, merge, write
  `data/processed/movies.parquet` (overwrite; create the folder if needed),
  print the report. Missing input files raise `FileNotFoundError` naming the
  file and pointing to `data/download_dataset.py`. *Done when:* `python -m src.data_prep.merge` on the real
  data writes the file; the report shows about 1,438 exact and 40 `year_pm1`
  matches (about 1,478 films, within 1,000-1,500); `imdb_id` is unique in the
  file; and `python -m pytest` passes. Record the actual numbers in the review
  packet.

## Files / areas

- `src/schemas/screenplay.py` - `MovieMeta` fields
- `src/data_prep/merge.py` - helpers, merge, `main()`
- `tests/test_merge.py` - new
- `tests/test_scene_parser.py` - `test_normalize_title` moves out
- `requirements.txt` - add `pyarrow`

## Data / contracts

**Inputs (`data/raw/`, observed):**

- `moviesum_{train,validation,test}.parquet` - 2,200 rows: `movie_name`
  (`Title_YYYY`), `imdb_id` (`tt\d+`, 2,188 unique), `script` (XML-tagged),
  `summary`.
- `tmdb_train.parquet` - 9,999 rows (9,767 unique `id`, 232 exact duplicate
  rows); no IMDb ID; `release_date` is `YYYY-MM-DD` text (22 empty);
  `budget`/`revenue` use `0` for unknown; list columns are stored as text.

**Output `data/processed/movies.parquet`** (generated, gitignored,
overwritten on each run):

| Column | Type | Notes |
|---|---|---|
| `imdb_id` | str | unique key, from MovieSum |
| `tmdb_id` | int | TMDB `id`; not required to be unique |
| `title` | str | TMDB title |
| `year` | int | MovieSum year |
| `split` | str | `train` / `validation` / `test` from MovieSum |
| `match_method` | str | `exact` or `year_pm1` |
| `script`, `summary` | str | unchanged from MovieSum |
| `budget`, `revenue` | Int64, nullable | `0` -> missing |
| `genres`, `cast`, `production_companies`, `production_countries` | list[str] | unparseable -> `[]`, counted |
| `runtime`, `vote_count` | int | from TMDB |
| `vote_average`, `popularity` | float | from TMDB |
| `original_language` | str | from TMDB |
| `director` | str, nullable | from TMDB |

**Report** (dict returned with the table and printed by `main()`): counts for
TMDB duplicate rows/ids dropped, TMDB rows without a title, TMDB rows
without a year, malformed list
cells, MovieSum rows skipped for a bad `movie_name`, `exact`, `year_pm1`,
`ambiguous`, `unmatched`, duplicate `imdb_id` rows removed, and final rows.

**`MovieMeta`** gains optional `imdb_id`, `budget`, `revenue`,
`vote_average`, `vote_count`; existing fields and defaults are unchanged.

## Testing

- Test command: `python -m pytest` (configured in `AGENTS.md`), so each
  logic-bearing step ships its tests.
- `tests/test_merge.py` uses small hand-built DataFrames only. It never reads
  `data/raw/`, so tests run without the datasets.
- Logic to cover: `normalize_title`, `parse_list`, `clean_tmdb`,
  `clean_moviesum`, `merge_moviesum_tmdb` (cases listed in steps 2-4), and the
  `MovieMeta` defaults.
- The real-data run in Step 5 is a manual check recorded in the review packet,
  not a test.

## Notes for the AI

- Keep functions pure; file I/O lives only in `main()`.
- Use vectorized pandas (merges, `groupby`) for matching, not row loops.
  `parse_list` is applied per cell with `.map`, which is fine at this size.
- Use `pathlib.Path`; paths stay relative to the repo root, as in the existing
  `RAW_DIR` / `PROCESSED_DIR` constants.
- Don't add dependencies other than `pyarrow`; `ast` is standard library.
- The working tree has uncommitted work from before this feature
  (`requirements.txt` adds `datasets`; `data/download_dataset.py`,
  `.claude/settings.json`, and `.claude/skills/commit-msg/` are untracked).
  It is not part of this feature: the user should commit or set it aside
  before `/implement` creates the branch.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":9694,"specSha256":"76da60964b3bc1fd2b601cd0a84ef4e043c50afafc06afbbda107f40f104a25a","branch":"refs/heads/feature/dataset-merge-cleaning","head":"b5b0a9eda987ba6ce0e81555a042ec5560e6dcf8","baseRef":"refs/heads/main","baseCommit":"b5b0a9eda987ba6ce0e81555a042ec5560e6dcf8","sourceTree":"3f0795c29854c195c5776f3d5b371bdef6c71c5c","landing":"local-merge","absentOptional":[]} -->

## Try it now

From the repo root (overwrites `data/processed/movies.parquet` with the same
result; needs the raw files from `python data/download_dataset.py`):

```powershell
.\.venv\Scripts\python.exe -m src.data_prep.merge
```

Expected: the first line is `Wrote 1478 films to data\processed\movies.parquet`,
followed by the report counts, including `exact: 1438`, `year_pm1: 40`,
`ambiguous: 0`, `unmatched: 721`, and `final_rows: 1478`.
