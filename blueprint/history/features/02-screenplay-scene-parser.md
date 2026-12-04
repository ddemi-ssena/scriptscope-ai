# Feature: Screenplay scene parser

**From build-plan:** feature 2
**Build attempt:** 1
**Status:** verified
**Branch:** `feature/screenplay-scene-parser`

## Goal

Turn screenplay text into `Scene`s with heading, body text, and the characters
who speak in each scene. Two inputs share one `Scene` model:

- MovieSum scripts (XML-tagged, in `data/processed/movies.parquet`) are parsed
  from their tags with `parse_moviesum_xml`.
- Plain-text scripts (future user uploads, Feature 8) use `split_scenes` with
  a slugline pattern that also accepts common noisy forms.

Features 3 (emotion/pacing) and 4 (character graph) consume these scenes.

## In scope

- `Scene.characters: list[str]` (new field, default empty).
- `split_scenes(text)`: broader slugline pattern; heading whitespace
  normalized; text before the first slugline kept as a leading headless scene
  (see Data / contracts).
- `parse_moviesum_xml(script)` in a new `src/parser/moviesum_xml.py`, using the
  standard library's `xml.etree.ElementTree`:
  - one `Scene` per `<scene>`, heading from `<stage_direction>`;
  - characters from `<character>`, normalized;
  - empty scenes skipped and counted;
  - headless scenes merged into the previous scene, with a defined fallback
    for content before the first heading;
  - repair: a slugline mis-tagged as `<character>`, `<dialogue>`, or
    `<scene_description>` starts a new scene.
- Unit tests in `tests/test_scene_parser.py` and a new
  `tests/test_moviesum_xml.py`.

## Out of scope

- Detecting character cues in plain text. `split_scenes` returns
  `characters=[]` for now (see Open questions).
- Repairing tokenized spacing (`Do n't`, `gray .`): text is kept as is and
  revisited later if Feature 3 needs it.
- Filtering noisy character names (e.g. a sentence mis-tagged as
  `<character>`); names are normalized but not judged. Feature 4 can filter.
- Batch-parsing the dataset into a stored file, location/time-of-day fields,
  and any change to `data/processed/movies.parquet` or Feature 1 code.
- PDF input (Feature 8).

## Build loop

`workflow.stepReview` is `feature`: build all steps, then produce one review
packet. `workflow.checkpointCommits` is `disabled`, so there are no checkpoint
commits; `/complete` makes the final feature commit. Never accept a review
packet you have not read; split any diff too large to review.

## Build steps

- [x] **Step 1 - Scene field and plain-text parser** -
  - Add `characters: list[str] = Field(default_factory=list)` to `Scene`.
  - Replace `SLUGLINE` in `src/parser/scene_parser.py` with a pattern that
    accepts the forms listed in Data / contracts and rejects the listed
    non-headings. Keep the name `SLUGLINE` (the XML parser reuses it).
  - `split_scenes`: collapse whitespace runs in headings to one space; keep
    non-blank text before the first slugline as a leading scene with
    `heading=""` (index 0). Whitespace-only leading text creates no scene.
  - Update `test_split_scenes` for the leading `FADE IN:` scene.
  *Done when:* tests cover every accepted and rejected slugline example,
  heading whitespace, the leading-scene rule, text with no slugline at all
  (one headless scene), and empty input (`[]`); `python -m pytest` passes.
- [x] **Step 2 - MovieSum XML parser, core** - `parse_moviesum_xml(script:
  str) -> tuple[list[Scene], dict[str, int]]` and
  `normalize_character(name: str) -> str` in `src/parser/moviesum_xml.py`:
  - invalid XML, or a root other than `<script>`, raises `ValueError` with a
    clear message (chained from the parse error);
  - one scene per `<scene>` with a non-empty `<stage_direction>`; heading as
    in Step 1;
  - body text: the stripped text of each other child element in document
    order, one per line, joined with `\n` (character names, parentheticals
    and dialogue included as written); elements with empty text are left out;
  - characters: normalized `<character>` names, unique, in order of first
    appearance within the scene;
  - a `<scene>` with no element holding text is skipped and counted.
  *Done when:* tests cover heading, body order, character normalization and
  de-duplication, empty-scene skipping, unknown tags (their text is kept as
  body), invalid XML, and wrong root.
- [x] **Step 3 - Headless merge, leading fallback, repair** -
  - A scene without a non-empty `<stage_direction>` is merged into the
    previous scene: its body lines are appended and new characters added.
  - Fallback when there is no previous scene: all headless content before the
    first heading becomes one scene with `heading=""` at index 0. A script
    with no headings at all becomes that one scene.
  - Repair: a `<character>`, `<dialogue>`, or `<scene_description>` element
    whose stripped text matches `SLUGLINE` and is at most 100 characters
    starts a new scene with that text as heading; later elements of the same
    `<scene>` belong to the new scene. Longer text stays body (action that
    merely begins with `INT`/`EXT`).
  - `index` is assigned after merging and splitting: 0..n-1 with no gaps.
  - Counts: `empty_scenes_skipped`, `headless_merged`,
    `leading_headless_kept` (0 or 1), `repaired_splits`.
  *Done when:* tests cover merge into the previous scene, the leading
  fallback (with and without later headings), a no-heading script, each
  repair element type, the 100-character limit, continuous indexes, and the
  counts; `python -m pytest` passes; and a read-only run of
  `parse_moviesum_xml` over all films in `data/processed/movies.parquet`
  raises nothing. Record total scenes and summed counts in the review packet
  (expected near 200k scenes and about 4,200 repaired splits).

## Files / areas

- `src/schemas/screenplay.py` - `Scene.characters`
- `src/parser/scene_parser.py` - `SLUGLINE`, `split_scenes`
- `src/parser/moviesum_xml.py` - new: `parse_moviesum_xml`,
  `normalize_character`
- `tests/test_scene_parser.py` - updated and extended
- `tests/test_moviesum_xml.py` - new

## Data / contracts

**`Scene`** (pydantic v2): `index: int`, `heading: str`, `text: str = ""`,
`characters: list[str] = []` (new; default factory). `heading == ""` means a
leading headless scene; it only ever occurs at index 0.

**Slugline examples** (case-sensitive; leading whitespace allowed):

| Accepted | Rejected |
|---|---|
| `INT. KITCHEN - NIGHT` | `INTO THE NIGHT` |
| `EXT. STREET - DAY` | `EXTRA! EXTRA!` |
| `INT./EXT. CAR - MOVING` | `INTERNAL AFFAIRS` |
| `INT/EXT CAR` | `INT.` (nothing after it) |
| `I/E. CAR` | `EXTERIOR` (nothing after it) |
| `INT: CONVENIENCE STORE. DAY` | `int. kitchen` (lowercase) |
| `INT SISTINE CHAPEL NIGHT` | `Interior design is hard.` |
| `EXT ST. PETER'S SQUARE NIGHT` | |
| `INTERIOR - BRIDGE - DAY` | |
| `EXTERIOR - DAY` | |

**Heading normalization:** strip, then collapse each run of whitespace to one
space (`INT.  MIAMI AIRPORT` -> `INT. MIAMI AIRPORT`). No other change.

**Character normalization** (`normalize_character`): strip; remove trailing
parenthesized extensions, repeatedly (`JOHN (V.O.) (CONT'D)` -> `JOHN`);
collapse whitespace; uppercase (`Tom` -> `TOM`). A name that becomes empty is
not added.

**MovieSum XML (observed in all 1,478 films):** root `<script>` with only
`<scene>` children; inside a scene: `stage_direction` (0 or 1, normally
first), `scene_description`, `character`, `dialogue`, `parenthetical`. All
1,478 parse with `xml.etree`. 859 films start with headless content (mostly
title pages; median 297 characters, one 227,773); 812 headless scenes occur
after a heading; 652 scenes are empty; about 4,200 sluglines are tagged as
`character`/`dialogue`/`scene_description`.

**Counts dict** returned by `parse_moviesum_xml`: keys
`empty_scenes_skipped`, `headless_merged`, `leading_headless_kept`,
`repaired_splits`; all `int`, always present.

## Testing

- Test command: `python -m pytest` (configured in `AGENTS.md`); each step
  ships its tests.
- Tests use small inline strings only, never `data/`.
- The Step 3 full-corpus run is a manual, read-only check recorded in the
  review packet, not a test.

## Notes for the AI

- Standard library only (`re`, `xml.etree.ElementTree`); no new dependencies.
- `parse_moviesum_xml` only reads MovieSum data the user downloaded. User
  uploads (Feature 8) are plain text and go through `split_scenes`, never the
  XML parser.
- Pure functions, no file I/O in `src/parser/`.
- Keep `split_scenes`'s signature (`str -> list[Scene]`); it skips nothing, so
  it returns no counts.
- Don't change Feature 1 code or `movies.parquet`.

## Open questions

- **Plain-text characters:** `split_scenes` leaves `characters` empty. Cue
  detection for plain text (all-caps line before dialogue) is needed before
  Feature 4 can graph uploaded scripts; decide in Feature 4 or 8.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8772,"specSha256":"00c782cbcce73cb925b5ee0bb0acf14608daa8abf2968649cfaa3b72cfa0f178","branch":"refs/heads/feature/screenplay-scene-parser","head":"da9daef0df827d1b008f0692ca4d46bb8c18e323","baseRef":"refs/heads/main","baseCommit":"da9daef0df827d1b008f0692ca4d46bb8c18e323","sourceTree":"253e38f9406e33ca8bf7dcb3a3bd999a673b3572","landing":"local-merge","absentOptional":[]} -->

## Try it now

From the repo root (read-only; needs `data/processed/movies.parquet` from
Feature 1):

```powershell
.\.venv\Scripts\python.exe -c "import pandas as pd; from src.parser.moviesum_xml import parse_moviesum_xml; row = pd.read_parquet('data/processed/movies.parquet', columns=['title','script']).query('title == \"8MM\"').iloc[0]; scenes, counts = parse_moviesum_xml(row.script); print(len(scenes), counts); print(scenes[2].heading, scenes[2].characters)"
```

Expected output:

```
282 {'empty_scenes_skipped': 0, 'headless_merged': 0, 'leading_headless_kept': 0, 'repaired_splits': 0}
INT. TAXI -- DAY ['CAB DRIVER', 'WELLES']
```
