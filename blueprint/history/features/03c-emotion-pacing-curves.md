# Feature: Emotion & pacing curves

**From build-plan:** feature 3c
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/emotion-pacing-curves`

## Goal

For one film, draw a chart with three per-scene curves:
- **Pacing:** each scene's length in words.
- **Emotion:** the 3a tags, as a strip with one row per emotion and a dot
  sized by intensity.
- **Valence arc:** each tagged emotion turned into a signed value.

The chart goes to `data/processed/curves/<imdb_id>.png`. It is the visual the
coverage report (feature 7) and demo UI (feature 8) will show later. 3c makes
no API calls: it reads whatever 3a has already tagged.

## In scope

- New module `src/analysis/curves.py` with these parts:
  - **Pure curve data:** pacing for every headed scene, plus intensity and
    valence for the tagged scenes.
  - **A validating reader** for the 3a tag file.
  - **A matplotlib drawing function.**
  - **A CLI:** `python -m src.analysis.curves <imdb_id>`.
- **Pacing:** the word count of `Scene.text`, `len(text.split())`, for every
  scene with a heading. A shorter scene means faster pace.
- **Emotion strip:** one row per emotion (in `Emotion` order) and a dot at
  each tagged scene in its emotion's row, with dot size from
  `SceneAnalysis.intensity` (0-1).
  - Identity is shown by position, not color: the dataviz palette validator
    failed every 7-color set (colorblind separation and the normal-vision
    floor), so the user chose emotion rows over colored points.
- **Valence:**
  - `joy` maps to `+intensity`;
  - `anger`, `fear`, `sadness` and `disgust` map to `-intensity`;
  - `surprise` and `neutral` map to `0`.
- **Partial tagging:**
  - Pacing always covers every headed scene.
  - The emotion and valence curves show only tagged scenes. Lines break at
    untagged scenes instead of joining across them.
  - The chart title says "N of M scenes tagged".
  - A missing tag file means 0 of M tagged: pacing is still drawn, and the
    emotion panels are empty.
- Add `matplotlib` to `requirements.txt` and install it into `.venv`.

## Out of scope

- **Tagging:** no Gemini calls. Tagging a whole film stays with
  `python -m src.analysis.scene_tagger <imdb_id> --all`.
- **Other pacing measures:** dialogue share and function-based pacing.
- **Smoothing:** no rolling averages; curves show raw per-scene values.
- **Combined views:** multi-film comparison and dataset-wide statistics.
- **Later features:** the report (feature 7) and UI (feature 8).
- **The benchmark:** `src/benchmark/` and its data are untouched.

## Build loop

`workflow.stepReview` is `feature`. Build both steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Curve data and tag reader (no plotting)**
  - In `src/analysis/curves.py`:
    - add `VALENCE_SIGN: dict[Emotion, int]`: joy +1; anger, fear, sadness
      and disgust -1; surprise and neutral 0;
    - add a `FilmCurves` dataclass whose `scene_indexes`, `words`,
      `emotions`, `intensities` and `valences` lists line up by position.
      Untagged scenes hold `None` in the last three.
  - `read_analyses(path, scene_indexes) -> dict[int, SceneAnalysis]`:
    - returns `{}` for a missing file;
    - splits on `"\n"` only (lesson from fix F-03);
    - raises `ValueError` naming `file:line` for:
      - an invalid line;
      - a duplicate `scene_index`;
      - a `scene_index` that isn't one of the film's headed scenes.
  - `build_curves(scenes, analyses) -> FilmCurves`:
    - drops the leading headless scene (heading `""`), as the tagger does;
    - raises `ValueError` when no headed scene remains;
    - adds a `tagged_count` property.
  - Tests in `tests/test_curves.py`:
    - word counts;
    - valence for each of the 7 emotions;
    - the headless scene is dropped;
    - partial tags give `None` gaps and the right `tagged_count`;
    - a missing file gives `{}`;
    - the 3 reader errors, each with its line number;
    - a U+2028 character inside a line still reads (escaped in the test
      source);
    - no headed scenes raises.

  *Done when:* those tests pass and `python -m pytest` passes.

- [x] **Step 2 - Draw the chart and add the CLI**
  - Add `matplotlib` to `requirements.txt` and run
    `pip install -r requirements.txt` in `.venv`.
  - `draw_curves(curves, title, path)`:
    - builds `matplotlib.figure.Figure` directly (no `pyplot`, no window);
    - draws three stacked panels sharing a "Scene" x-axis (`Scene.index`):
      - pacing as bars of words per scene;
      - the emotion strip: one row per emotion, a single-color dot per
        tagged scene with area scaled by intensity, and the panel labeled
        "dot size = intensity";
      - valence as a line with markers on a -1..1 axis with a zero
        reference line;
    - the figure title is `"<title> (<imdb_id>) - N of M scenes tagged"`;
    - saves a PNG, creating the parent folder.
  - Colors follow the `dataviz` skill's reference palette: one series color
    (`#257de0`) for all three panels, gray inks and gridlines, and no
    categorical palette.
  - `main(argv)`:
    - takes the `imdb_id` argument;
    - reads `data/processed/movies.parquet` (raising `FileNotFoundError`
      that points to `python -m src.data_prep.merge` when it's missing);
    - finds the film (raising `ValueError` for an unknown `imdb_id`);
    - parses it with `parse_moviesum_xml`;
    - reads `data/processed/scene_analysis/<imdb_id>.jsonl`;
    - writes `data/processed/curves/<imdb_id>.png`, replacing any earlier
      chart, since it is derived from the inputs and can be rebuilt;
    - prints the output path and "tagged N of M scenes".
  - Tests:
    - `draw_curves` writes a file starting with the PNG signature, with full,
      partial and zero tagging;
    - `main` with paths pointed at `tmp_path` writes the PNG and prints the
      counts;
    - an unknown `imdb_id` raises.

  *Done when:*
  - the tests pass and `python -m pytest` passes;
  - `python -m src.analysis.curves tt0134273` writes
    `data/processed/curves/tt0134273.png` and prints "tagged 5 of M scenes".
    This uses local data only.

## Files / areas

- `src/analysis/curves.py` (new)
- `tests/test_curves.py` (new)
- `requirements.txt` (adds `matplotlib`)
- Read only:
  - `src/schemas/screenplay.py` (`Scene`, `SceneAnalysis`, `Emotion`);
  - `src/parser/moviesum_xml.py` (`parse_moviesum_xml`);
  - `src/analysis/scene_tagger.py` (`OUTPUT_DIR`, `MOVIES_FILE`, headless
    rule).

## Data / contracts

- **Inputs** (local, gitignored, read only):
  - `data/processed/movies.parquet`: columns `imdb_id`, `title`, `script`;
  - `data/processed/scene_analysis/<imdb_id>.jsonl`: one `SceneAnalysis`
    JSON object per line, as 3a writes it, and possibly covering only some
    scenes (`--limit`).
- **Output:** `data/processed/curves/<imdb_id>.png` (gitignored and
  regenerable). Nothing else is written.
- **Errors** fail loudly with clear messages: missing dataset, unknown film,
  invalid tag lines, a film with no headed scenes. A missing tag file is not
  an error, because the chart then shows 0 tagged.
- `FilmCurves` stays in memory only and is not a persisted contract.

## Testing

- `python -m pytest`, with tests in `tests/test_curves.py`.
- The tests use small hand-made `Scene` and `SceneAnalysis` lists and
  `tmp_path` files, never the real dataset or the network.
- PNG tests check that the file exists and starts with
  `b"\x89PNG\r\n\x1a\n"`. They don't compare pixels.
- The visual check of the real chart is a manual Try It Now on 8MM.

## Notes for the AI

- **The valence mapping is our own simplification**, not a GoEmotions rule.
  Name it in the module docstring.
- **The 8MM chart will show only 5 tagged scenes** until the user tags the
  whole film. That's expected, not a bug.
- **Keep file I/O at the edges.** `build_curves` and `read_analyses` logic
  are pure, or read only the one file they are given.
- **Use the `\n`-only split and escaped test characters** (lessons from F-03
  and F-04).


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8083,"specSha256":"04a3139f5f660334f770cd5196be1e0fd9222b062cc01c881925527db70e2625","branch":"refs/heads/feature/emotion-pacing-curves","head":"67c01da68fbf586dd8bcfa326eb3017ce0906b84","baseRef":"refs/heads/main","baseCommit":"67c01da68fbf586dd8bcfa326eb3017ce0906b84","sourceTree":"5bc68306d2f9b82ccebc7a42f84fe137ae74fce8","landing":"local-merge","absentOptional":[]} -->

## Try it now

From the repo root (local data only, no API call):

```powershell
.\.venv\Scripts\python.exe -m src.analysis.curves tt0134273
```

Expected: it prints `Wrote data\processed\curves\tt0134273.png: tagged 5 of
282 scenes`. The PNG, titled "8MM (tt0134273) - 5 of 282 scenes tagged", shows
word-count bars across all 282 scenes, five dots in the "neutral" row near
scene 0, and five points at 0 on the valence line.
