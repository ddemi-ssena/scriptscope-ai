# Feature: Arc in RAG notes

**From build-plan:** feature 12b
**Build attempt:** 1

**Branch:** feature/arc-in-rag-notes
**Status:** verified

## Goal

The RAG store finds reference films by plot summary and by scene structure.
Since 12a, a tagged film has an emotion-arc summary, but the store ignores it.
This feature describes a tagged highly rated film's arc in one short note and
indexes it, so a tagged dataset film's reference films can also be matched on
arc shape: for example, "dark middle, ends brighter".

## In scope

- **Arc note** (`arc_note(arc)` in `src/rag/documents.py`). Plain English built
  from the 12a arc numbers, with words for search and numbers for readers:
  - **Tone of each third.** Each third's valence becomes a word:
    - below -0.3: dark;
    - -0.3 to -0.1: somewhat dark;
    - -0.1 to 0.1: neutral;
    - 0.1 to 0.3: somewhat bright;
    - above 0.3: bright.

    The value follows in brackets.
  - **Ending.** "ends brighter than its middle" when `ending_shift` is above
    0.1, "ends darker than its middle" below -0.1, otherwise "ends close to its
    middle".
  - **Turning points.** Their count.
  - **Variety.** Emotion variety as a word: under 0.5 narrow, 0.5 to 0.75
    mixed, above 0.75 varied. The value follows.
  - **Main functions.** The three largest narrative-function shares, with
    percentages.

  Example: "Emotional arc: a dark beginning (-0.33), a dark middle (-0.59) and
  a dark end (-0.48); it ends brighter than its middle. 0 turning points.
  Varied emotions (0.84). Most scenes are transition (30%), action (20%) and
  setup (17%)."
- **A third document kind, `arc`.** We keep the structure note unchanged and
  add a separate `<imdb_id>:arc` document.
  - **Why not append the arc to the structure note.** That would change how
    the structure notes of tagged films embed. An untagged film or an
    uploaded draft, which never has an arc, would then match tagged films
    differently on structure.
  - **Which films get one.** `film_documents` adds the document for every
    indexed film whose tags give an arc.
  - **Counts.** `counts["arc"]` holds how many films got one; `store build`
    prints it.
- **Shared helper.** `film_arc(imdb_id, scenes)` moves from `norms._film_arc`
  to `src/analysis/arc.py`. Norms and the RAG documents both use it, and the
  norms behaviour does not change.
- **Query.**
  - **Tagged dataset film.** When the film has an arc, `similar_to_film` adds
    a third query with its `arc_note` against `arc` documents. The lists
    alternate summary, structure, then arc.
  - **Untagged films and drafts.** Untagged dataset films and uploaded drafts
    (`similar_to_scenes`) query exactly as before.
- **Shown everywhere.** `ReferenceFilm.matched_on` allows `"arc"`. The report
  line, the assessment line and the UI already print `matched on
  <kind>`, so they show "arc" with no further change.
- **CLI.** `store search --kind` accepts `arc`.

## Out of scope

- Arc comparisons, norms or report sections (12a).
- Tagging drafts, or arc queries for drafts.
- Changing the summary or structure documents, the embedding model, or the
  alternation rule.
- Ranking films by numeric arc distance instead of text similarity.

## Build loop

`workflow.stepReview` is `feature`: build all steps, then stop once for review at
the end. `workflow.checkpointCommits` is `disabled`, so there are no per-step
commits. `/complete` makes the single feature commit on
`feature/arc-in-rag-notes`.

## Build steps

- [x] **1. Shared helper and arc note.**
  - Move `film_arc` into `src/analysis/arc.py`; norms uses it.
  - Add `arc_note(arc)` and the `ARC` kind constant to `documents.py`.
  - `film_documents` adds arc documents and counts them.

  **Done when:**
  - norms tests pass unchanged;
  - `tests/test_rag_documents.py` shows the exact example note for known
    numbers;
  - the tone, ending and variety words follow the thresholds at their edges;
  - a tagged high-tier film gets three documents, including
    `<id>:arc` with `kind: "arc"`;
  - an untagged one keeps two;
  - a film with too few tags gets no arc document;
  - `counts["arc"]` is right.

- [x] **2. Query and kind.**
  - `similar_to_film` adds the arc query for a tagged film.
  - `matched_on` allows `"arc"`.
  - `search --kind arc` works, and `build` prints the arc count.

  **Done when** `tests/test_rag_store.py` (HashEmbedding, fake tag files)
  shows:
  - a tagged film's references alternate summary, structure and arc, with
    the film itself excluded;
  - an untagged film gives the same results as before;
  - `similar_to_scenes` never returns `arc` matches;
  - the CLI prints the arc count.

  `python -m pytest` is green.

- [x] **3. Real run.**
  - Run `python -m src.rag.store build`.
  - Run `python -m src.rag.store similar tt0120586` (American History X).
  - Run `python -m src.rag.store search "a dark middle and it ends brighter
    than its middle" --kind arc`.
  - Record in `## Results`: the arc document count, the references and their
    `matched_on`, and one sentence on whether the arc matches look sensible.

  **Done when:** the build reports arc documents equal to the tagged
  high-tier films with an arc, the `similar` output has at least one `arc`
  match, and Results holds the outputs.

## Files / areas

- `src/analysis/arc.py`: `film_arc`
- `src/report/norms.py`: uses `film_arc`
- `src/rag/documents.py`: `ARC`, `arc_note`, arc documents and count
- `src/rag/store.py`: arc query, `--kind arc`, build output
- `src/schemas/rag.py`: `matched_on` literal
- `tests/test_rag_documents.py`, `tests/test_rag_store.py`

## Data / contracts

- Chroma collection `successful_films` (under the gitignored
  `data/processed/rag/`):
  - it gains documents with id `<imdb_id>:arc` and metadata `kind: "arc"`,
    plus the same title, year, rating and genres fields as the others;
  - the store is rebuilt from scratch by `build`, so no migration is needed.
- `ReferenceFilm.matched_on: Literal["summary", "structure", "arc"]`. Saved
  reports with the old two values still load.
- Arc notes come from saved tags only. Nothing here calls an LLM or the
  network; embeddings stay the local default model.

## Testing

- Unit tests with fake tag files and `HashEmbedding` under `python -m pytest`;
  no model download, LLM or real dataset.
- The real build and queries are evidence recorded in Results.
- Baseline: `python -m pytest` gave 489 passed after the 12a merge.

## Notes for the AI

- Today only 7 highly rated films have arcs, so arc matches come from those 7.
  Results should say so. The store gains more as the corpus fills and
  `store build` is run again.
- The word thresholds are this spec's choice; keep them as named constants.
- Untracked `draft.txt` in the repo root is the user's; leave it alone.

## Results

Run on 2026-12-13, with 18 corpus films tagged.

- **Build:** `python -m src.rag.store build` indexed 1,023 documents for 513
  films, with an arc note for 7 of them. That equals `arc_films: 7` from
  `norms build`, the tagged high-tier films.
- **Arc notes:** for example, *American History X*: "a dark beginning (-0.33),
  a dark middle (-0.59) and a dark end (-0.48); it ends brighter than its
  middle. 0 turning points. Varied emotions (0.84). Most scenes are transition
  (30%), action (20%) and setup (17%)."
- **`similar tt0120586 --k 6`:**
  1. Scream (summary)
  2. Moonlight (structure)
  3. Shaun of the Dead (arc, 0.012)
  4. The Breakfast Club (summary)
  5. Into the Wild (structure)
  6. John Wick (arc, 0.026)

  The lists alternate as specified, and the film itself is excluded.
- **`search "a dark middle and it ends brighter than its middle" --kind arc`:**
  American History X, then JFK, then Les Misérables. All three have dark
  thirds, and only American History X "ends brighter".
- **Plausibility:** the arc matches make sense. Shaun of the Dead is dark in
  all three thirds, like American History X, while the summary and structure
  matches differ. With only 7 arc notes, the arc channel can only pick among
  those 7. It improves as the corpus fills and `store build` is run again.
- **Bug found by the real run:** a film with a single emotion printed its
  diversity as "-0.00" (negative zero from the entropy sum).
  `emotion_diversity` now returns 0.0, and a test covers it.
- **Test changes:** two existing tests now include `counts["arc"]`: the exact
  `film_documents` counts test and the CLI build output test. The RAG test
  files also no longer read the real `data/processed/scene_analysis` folder
  (autouse `tags_dir` fixture).


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8597,"specSha256":"d1311b7de8f0ba296ef70924847279de07b6afaffbca6440d7de6b494b5eadc9","branch":"refs/heads/feature/arc-in-rag-notes","head":"fba2cb57e567b976d04713a5338595a0fcd23c22","baseRef":"refs/heads/main","baseCommit":"fba2cb57e567b976d04713a5338595a0fcd23c22","sourceTree":"a07936d65c3ca8907bd45e5050335607d75f2efe","landing":"local-merge","absentOptional":[]} -->

## Try it now

Find reference films for a tagged corpus film (local, no API call):

```powershell
python -m src.rag.store similar tt0120586 --k 6
```

Results alternate "matched on summary", "structure" and "arc". With the store
built on 2026-12-13, the arc rows are Shaun of the Dead and John Wick. After
more corpus films are tagged, run `python -m src.report.norms build` and
`python -m src.rag.store build` again to add their arc notes.
