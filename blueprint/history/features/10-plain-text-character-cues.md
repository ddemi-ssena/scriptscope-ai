# Feature: Plain-text character cues

**From build-plan:** feature 10
**Build attempt:** 1

**Branch:** feature/plain-text-character-cues
**Status:** verified

## Goal

Uploaded drafts (`.txt`, or `.pdf` turned into text by `src/web/uploads.py`) go
through `split_scenes`, which leaves `Scene.characters` and `Scene.speech_counts`
empty. So for the product's main path, a writer's own draft, the coverage report
skips the character network, the reception tier and the dialogue comparisons.
This feature detects speaker cues (a character name in capitals on its own line,
directly above dialogue) in plain text. Those sections then run for drafts the
same way they do for dataset films. It also measures how well the cues match the
MovieSum XML `<character>` tags.

## In scope

- Cue detection inside `split_scenes` that fills `characters` (first-appearance
  order) and `speech_counts` (one per cue) for each headed scene.
- Extensions such as `(V.O.)`, `(O.S.)` and `(CONT'D)` are stripped with the
  existing `normalize_character`. `X'S VOICE` variants are still merged later by
  the existing `merge_voice_variants`.
- The coverage report for `source == "file"` builds the character graph,
  reception tier and dialogue comparisons when cues were found. When none were
  found, it skips them with a clear reason.
- A one-off agreement measurement on MovieSum films rendered to plain text, with
  the numbers recorded in this spec's Results.
- Updated user-facing wording: the upload hint in `index.html`, `FILE_CAVEAT`,
  and the README Limitations section.

## Out of scope

- Emotion tagging for uploaded drafts (the `emotion` skip for files stays).
- OCR for scanned PDFs, or better PDF layout extraction (pypdf stays as is).
- Turkish scripts, Fountain/FDX formats and dual dialogue.
- Retraining the reception model or rebuilding the norms and RAG store.
- The tagged corpus and emotion arc features (features 11 and 12).

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/plain-text-character-cues`.

## Build steps

- [x] **1. Detect cues in `split_scenes`.** Move `CHARACTER_EXTENSION` and
  `normalize_character` from `src/parser/moviesum_xml.py` into
  `src/parser/scene_parser.py`, and import them back in `moviesum_xml.py`. This
  avoids a circular import, because `moviesum_xml` already imports `SLUGLINE`
  from `scene_parser`. In a headed scene, a line is a cue when all of these hold:
  - stripped, it is not a slugline;
  - after `normalize_character`, the name is non-empty, at most 4 words and at
    most 40 characters;
  - the name has at least one letter and no lowercase letters;
  - the name uses only letters, digits, spaces and `.'-&#`, and does not end in
    `. ! ? :`;
  - the name is not in a small stop list of layout words (`CONTINUED`, `MORE`,
    `THE END`, `FADE IN`, `FADE OUT`, `FADE TO BLACK`, `CUT TO`, `INTERCUT`,
    `BACK TO SCENE`, `MONTAGE`, `END MONTAGE`, `SUPER`, `TITLE`);
  - the next line exists and is not blank, so dialogue follows it directly.

  The leading headless scene (front matter, such as the title page) never gets
  cues. Cue lines stay in `Scene.text`, as the XML parser keeps them.
  Update the `split_scenes` docstring.
  **Done when:** new tests in `tests/test_scene_parser.py` cover a standard
  scene, extensions merging into one name, a repeated speaker counted twice,
  transitions, `CONTINUED` and the other stop words, capitalized action ending
  in punctuation, a cue on the last line, the front-matter scene, and a scene
  with no dialogue (empty fields). `tests/test_moviesum_xml.py` passes unchanged
  and `python -m pytest` is green.

- [x] **2. Measure agreement on MovieSum.** Write a throwaway script in the
  session scratchpad (not committed). It takes 50 films from the `validation`
  split of `data/processed/movies.parquet` and renders each XML script to plain
  text: heading, description, cue line, dialogue. It does this in two layouts:
  (a) a blank line between blocks, (b) no blank lines (how PDFs often extract).
  It runs `split_scenes` on both and compares each film's per-character speech
  totals (after `normalize_character`) with `parse_moviesum_xml`. It reports
  micro precision and recall of speeches, and the character-set overlap.
  Targets for layout (a): precision ≥ 0.95, recall ≥ 0.90. Tune the step 1
  rules at most once if (a) misses them. Report layout (b) as measured.
  **Done when:** both layouts' numbers and any rule change are recorded under
  `## Results` in this file. A miss after one tuning round is reported as is,
  not tuned further.

- [x] **3. Use cues in file reports.** In `src/report/coverage.py`, branch on
  whether any headed scene has `speech_counts`, not on `source == "file"`, for:
  - characters: the same path as dataset films, with `imdb_id` `""`;
  - reception: `predict_scenes(..., in_training=False)`;
  - comparisons: add `DIALOGUE_FEATURES` when cues were found.

  With no cues, skip characters and reception with the reason "no character
  cues were found (speaker names in capitals on their own line above
  dialogue)". Change `FILE_CAVEAT` to say that cues are detected from layout,
  so dialogue and character numbers are approximate. Keep the reference-films
  caveat only when no cues were found. The RAG query needs no change:
  `structural_note` already uses `speech_counts`.
  **Done when:** in `tests/test_report_coverage.py`, a draft with cues has
  `characters`, `reception` and dialogue comparisons filled, plus a graph PNG.
  A draft without cues skips them with the new reason. The existing file-report
  test is updated, and `python -m pytest` is green.

- [x] **4. Update the wording.** Change the `#form-note` hint in
  `src/web/static/index.html` and the README Limitations bullet to describe
  layout-based cue detection and its limits.
  **Done when:** neither file says that uploads have no character cues, and
  `python -m pytest` is green. Then run `python -m src.report.coverage report
  --file <a draft with cues> --no-llm`; its output shows `characters: filled`
  and `reception: filled`.

## Files / areas

- `src/parser/scene_parser.py` - cue rules, `normalize_character` moved here
- `src/parser/moviesum_xml.py` - import `normalize_character` from `scene_parser`
- `src/report/coverage.py` - characters, reception and comparisons for files
- `src/web/static/index.html`, `README.md` - wording
- `tests/test_scene_parser.py`, `tests/test_report_coverage.py`

## Data / contracts

- `Scene` is unchanged. Its existing `characters` and `speech_counts` fields are
  filled for plain text with the same meaning as for XML: normalized uppercase
  names, and one speech per cue.
- `CoverageReport` is unchanged. Only the `skipped` reason strings and
  `caveats` text for file reports change. Saved reports are regenerated per
  run, so nothing needs migrating.
- No new dependency.

## Testing

- Unit tests run with `python -m pytest`, as listed in each step. They use
  in-memory text and the existing `env` fixture in `test_report_coverage.py`,
  not `data/`.
- The step 2 measurement needs the local `data/processed/movies.parquet`. It is
  evidence recorded in Results, not a committed test.
- No browser tests are configured. The upload hint is checked by reading the
  file, and the demo UI is optionally checked by hand.

## Notes for the AI

- Keep the rules as a few module constants and a small `_cue_name(line, next_line)`
  helper. Do not add a class or configuration.
- Shouted dialogue in capitals ("NO!") is excluded by the trailing-punctuation
  rule. Shouted dialogue without punctuation can still slip through; state it in
  Results.
- `uploads.py` needs no change. A PDF may lose blank lines, which is why step 2
  measures layout (b).
- A local branch `fix/retry-gemini-timeouts` exists at `main`'s head and is
  unrelated. Leave it alone.

## Results

Checked on 2026-12-11:

- `python -m pytest`: 438 passed (408 before the feature).
- Step 2 agreement: 50 random `validation` films (`random_state=0`), rendered
  from XML to plain text, measured with a throwaway scratchpad script (not
  committed). The comparison covers per-character speech totals against
  `parse_moviesum_xml`.

| Layout | Speech precision | Speech recall | Characters found / in XML |
|---|---|---|---|
| (a) blank line between blocks, cue directly above dialogue | 1.000 | 0.949 | 2,409 / 2,899 (all 2,409 correct) |
| (b) no blank lines (how PDFs often extract) | 0.993 | 0.949 | 2,493 / 2,899 (2,409 correct) |

  - Layout (a) meets both targets, so the step 1 rules were not tuned.
  - Missed speakers fall into four groups:
    - MovieSum tagging errors: `INT.` and `EXT.` appear as character tags.
    - Speakers written as `NAME:` (`VIAGO:`, `DEACON:`).
    - Names ending in a dot (`A.J.`).
    - Names with non-ASCII letters (`DR. ASBJØRNSEN`). This matters for
      Turkish scripts later.
  - In layout (b), headings without `INT.`/`EXT.` (`KYA'S HOUSE - DAY`) and a
    few action lines in capitals become false speakers.
  - Shouted dialogue in capitals without punctuation can still pass as a cue.
- Safety change outside the numbered steps: a line longer than 140 characters
  (`MAX_CUE_LINE`) is never treated as a cue. This keeps very long lines in
  uploads away from the regexes. A test with a 200,000-character line covers
  it. The measured numbers did not change.
- `python -m src.report.coverage report --file <scratchpad cue-draft.txt>
  --no-llm` printed `characters: filled` and `reception: filled`, with
  `emotion` and `assessment` skipped as expected.
- Gates: the audit and `/check` are manual and were not run. Independent review
  was not selected: the change has no auth, no persisted data, no external side
  effects and no new boundary, and the upload limits are unchanged. The demo UI
  was not opened in a browser.



<!-- blueprint:completion {"schemaVersion":2,"specBytes":10016,"specSha256":"2f3834856b203bd26ab319b6987943086538d2b21a0db49e2c67fefb142fa3c2","branch":"refs/heads/feature/plain-text-character-cues","head":"da51ce458f937abf9cba72f3c5bffe3eff2e975b","baseRef":"refs/heads/main","baseCommit":"da51ce458f937abf9cba72f3c5bffe3eff2e975b","sourceTree":"2b13dfee07a1508ba81be9b6756527c37b0c4bfe","landing":"local-merge","absentOptional":[]} -->

## Try it now

Run or do:

```powershell
@"
INT. STATION - NIGHT

Mara waits.

MARA
It is late.

JONAS (O.S.)
Later than you think.
"@ | Set-Content draft.txt
.\.venv\Scripts\python.exe -m src.report.coverage report --file draft.txt --no-llm
```

Expected:

```
  characters: filled
  reception: filled
```

The output also includes `emotion: skipped - scene tagging runs only on dataset films.`, and the report is written to `data\processed\reports\file-draft\` with a `graph.png`.

This proves:

Speaker cues in a plain-text draft are detected, so the character and reception sections are no longer skipped.
