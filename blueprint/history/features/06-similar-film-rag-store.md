# Feature: Similar-film RAG store

**From build-plan:** feature 6
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/similar-film-rag-store`

## Goal

Index the "successful" films into a local Chroma vector store, with two
documents for each film:
- the dataset's plot summary;
- a generated structural note.

Then retrieve the most similar reference films for a text, a screenplay or
a dataset film. The coverage report (feature 7) will cite these references
as structural examples. The feature makes no LLM or API calls.

## In scope

- **"Successful":** TMDB `vote_average` at or above feature 5's high-tier cut
  point.
  - The cut point is read from `data/processed/reception/meta.json` (`cuts[1]`,
    currently 7.300), so the two features agree. Today that gives 513 films.
  - When the file is missing, `build` raises `FileNotFoundError` telling you
    to run `python -m src.reception.baseline train` first.
- **Documents:** two per successful film.
  - `<imdb_id>:summary`: the dataset `summary` text.
  - `<imdb_id>:structure`: a structural note generated from the screenplay
    with `script_features` (feature 5) and the character-graph functions
    (feature 4).
    - It covers scenes and length, interior and night shares, dialogue, the
      number of speaking characters, the top 3 characters with their speech
      shares, and graph density.
    - It is plain English sentences with numbers rounded for reading.
  - **Skips:**
    - a film whose script has no headed scenes or invalid XML gets the summary
      document only;
    - a film with an empty summary gets the structure document only;
    - each case is counted in the build output.
- **Metadata on every document** (scalars only, as Chroma requires):
  - `imdb_id`, `title`, `year` (0 when missing), `vote_average`;
  - `kind` (`summary` or `structure`);
  - `genres`, joined with `", "`.
- **Store:** `chromadb.PersistentClient` at `data/processed/rag/chroma/`.
  - The collection is `successful_films`, using cosine distance.
  - `build` deletes and recreates it, since it's regenerable, so reruns
    don't duplicate documents.
- **Embeddings:** Chroma's default local `all-MiniLM-L6-v2` (ONNX, on the
  CPU).
  - The first `build` downloads the model once (about 80 MB) into Chroma's
    cache. It needs no API key.
  - The embedding function is a parameter, so tests can inject a small
    deterministic fake and never download it.
- **Retrieval** returns `ReferenceFilm` results (a new `src/schemas/rag.py`):
  - `search(text, k=5, kind=None)`:
    - queries for `k * 4` documents;
    - keeps each film's best (lowest) distance;
    - returns the top `k` films, with ties broken by `imdb_id`.
  - `kind` limits the search to `summary` or `structure` documents.
  - `similar_to_scenes(scenes, k)`: queries with the screenplay's structural
    note. This is the seam features 7 and 8 will use for an uploaded draft.
  - `similar_to_film(imdb_id, k)`: queries with that film's summary and its
    note, merges the results, and **excludes the film itself**.
- **CLI:** `python -m src.rag.store`, with three commands:
  - `build`;
  - `search "<text>" [--k N] [--kind summary|structure]`;
  - `similar <imdb_id> [--k N]`.

  It prints a ranked list of title, year, rating, the kind matched and the
  distance.
- Add `chromadb` to `requirements.txt` and install it. Chroma brings
  `onnxruntime`, which has a Python 3.14 wheel (1.32.0); chromadb is 1.5.9.

## Out of scope

- **Scene-level summaries** or any LLM-generated text, and Gemini
  embeddings.
- **pgvector**, `DATABASE_URL` and servers.
- **Non-successful films:** indexing them, or filtering by genre or year.
  The metadata is stored for later use.
- **Reranking, hybrid search and evaluating retrieval quality.**
- **Later features:** the coverage report text (7) and the UI (8).

## Build loop

`workflow.stepReview` is `feature`. Build all steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Documents (pure)**
  - New `src/rag/__init__.py` and `src/rag/documents.py`:
    - a `RagDocument` dataclass (`id`, `text`, `metadata`);
    - `structural_note(scenes) -> str`;
    - `film_documents(movies: pd.DataFrame, high_cut: float) -> tuple[list[RagDocument], dict[str, int]]`,
      returning the documents and the skip counts.
  - Tests in `tests/test_rag_documents.py`:
    - the note's sentences for a small hand-made film;
    - only films at or above the cut are included (the boundary value is
      included);
    - two documents per film with the right ids and metadata;
    - a missing year becomes 0;
    - an unparseable script gives the summary document only and is counted;
    - an empty summary gives the structure document only and is counted;
    - genres are joined into one string.

  *Done when:* those tests pass.

- [x] **Step 2 - Chroma store and retrieval**
  - Add `chromadb` to `requirements.txt` and install it.
  - Add the `ReferenceFilm` schema: `imdb_id`, `title`, `year`,
    `vote_average`, `matched_on` (`summary` | `structure`), `distance`, and
    `excerpt` (the first 200 characters of the matched document).
  - `src/rag/store.py`:
    - `build_store(documents, path, embedding_function=None)`;
    - `open_store(path, embedding_function=None)`;
    - `search`, `similar_to_scenes` and `similar_to_film`.
    - `None` means Chroma's default embedding function.
  - Tests in `tests/test_rag_store.py`:
    - they use a fake embedding function (hashed bag-of-words vectors) and
      `tmp_path`;
    - rebuilding twice doesn't duplicate documents (the count stays the
      same);
    - search returns at most `k` distinct films, best first;
    - the `kind` filter;
    - `similar_to_film` excludes the query film;
    - searching an empty or missing store raises a clear error telling you
      to run `build`.

  *Done when:* those tests pass.

- [x] **Step 3 - CLI and the real index**
  - `main(argv)` with `build`, `search` and `similar`.
  - Errors:
    - a missing `movies.parquet` raises `FileNotFoundError` pointing to
      `src.data_prep.merge`;
    - a missing reception `meta.json` raises `FileNotFoundError` pointing to
      the reception `train` command;
    - an unknown `imdb_id` raises `ValueError`.
  - Tests: CLI `build` then `search` and `similar` on a tiny parquet with
    the fake embedding injected through a module-level seam, plus the three
    errors.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.rag.store build` indexes the real data, printing films,
    documents and skips (about 513 films);
  - `python -m src.rag.store similar tt0134273` prints 5 reference films,
    none of them 8MM itself.

- [x] **Step 4 - Alternate summary and structure matches (review change)**
  - Structure notes share one sentence template, so their cosine distances
    (about 0.02) are far below summary distances (about 0.5). Merging by
    distance meant summary matches never appeared.
  - `similar_to_film` now alternates the two ranked lists, summary first,
    skipping films already listed, up to `k`. Each result still names what
    it matched on.
  - Test: results alternate `summary`, `structure` when both lists have
    distinct films.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.rag.store similar tt0134273` shows both summary and
    structure matches, none of them 8MM.

## Files / areas

- **New:**
  - `src/rag/__init__.py`, `src/rag/documents.py` and `src/rag/store.py`;
  - `src/schemas/rag.py`;
  - `tests/test_rag_documents.py` and `tests/test_rag_store.py`.
- **Changed:** `requirements.txt` (`chromadb`).
- **Reused, unchanged:**
  - `src.reception.features.script_features`;
  - `src.analysis.character_graph` (merge, graph, metrics);
  - `src.parser.moviesum_xml.parse_moviesum_xml`;
  - `MOVIES_FILE`;
  - `data/processed/reception/meta.json`.

## Data / contracts

- **Inputs:**
  - `data/processed/movies.parquet`, columns `imdb_id`, `title`, `year`,
    `genres`, `summary`, `script` and `vote_average`;
  - `data/processed/reception/meta.json` (`cuts`).
- **Output:** the Chroma store at `data/processed/rag/chroma/` (gitignored and
  regenerable), with collection `successful_films` and document ids
  `<imdb_id>:summary` and `<imdb_id>:structure`.
- **`ReferenceFilm`** is the retrieval result that feature 7 cites:
  - `imdb_id`, `title`, `year`, `vote_average`;
  - `matched_on` (`summary` | `structure`);
  - `distance` (cosine; lower is closer);
  - `excerpt`.
- **Errors:**
  - missing inputs and unknown films fail loudly;
  - searching a missing or empty store raises `FileNotFoundError` or
    `ValueError` telling you to run `build`;
  - skipped documents are counted, never silently dropped.

## Testing

- `python -m pytest`, with hand-made scenes and tiny DataFrames.
- **The fake embedding function keeps tests offline:** no model download
  and no network.
- The real index and retrieval quality are the manual Try It Now: the
  references are judged by eye, not asserted.

## Notes for the AI

- **Copyright:** summaries and scripts are MovieSum research data. The store
  stays local and gitignored, and the CLI prints at most a 200-character
  excerpt.
- **Chroma version:** check the installed chromadb API (`get_or_create_collection`,
  `delete_collection`, `metadata={"hnsw:space": "cosine"}` or its current
  equivalent) in step 2, and follow it rather than older examples.
- **Telemetry:** disable Chroma's anonymized telemetry with
  `Settings(anonymized_telemetry=False)`, so nothing about this project is
  sent anywhere.
- **Keep `structural_note` and `film_documents` pure.** I/O belongs only in
  `store.py` and the CLI.
- **Use escapes, not raw separator characters,** in test strings (lesson
  from F-04).


<!-- blueprint:completion {"schemaVersion":2,"specBytes":9839,"specSha256":"71cf2d20ad441ab2911a5dd73f852cbe2d28e8ae1096a0432a795b88c08fff20","branch":"refs/heads/feature/similar-film-rag-store","head":"b0176aa2d8c3f0d9c62df8d28f63ba85fcb58535","baseRef":"refs/heads/main","baseCommit":"b0176aa2d8c3f0d9c62df8d28f63ba85fcb58535","sourceTree":"10dfc0c48aeef14dbdaa65b90759f3115b8da029","landing":"local-merge","absentOptional":[]} -->

## Index results

Generated by `build` on 2026-12-07. The Chroma store is gitignored, so this is
the durable record.

- 1,016 documents for 513 films (vote_average >= 7.300); 0 without summary,
  10 without a structure note (no headed scenes).
- `similar tt0134273` (8MM): Psycho (summary, 0.509), Road to Perdition
  (structure, 0.020), The Departed (summary, 0.521), Saving Mr. Banks
  (structure, 0.021), The Conjuring (summary, 0.532).
- Known risk: structure notes share one sentence template, so their distances
  cluster near 0.02 and they carry little signal. `similar` alternates the two
  lists; `search` without `--kind` still ranks both kinds by raw distance.

## Try it now

From the repo root (local data only, no API call; the first `build`
downloads Chroma's MiniLM model once):

```powershell
.\.venv\Scripts\python.exe -m src.rag.store build
.\.venv\Scripts\python.exe -m src.rag.store similar tt0134273
.\.venv\Scripts\python.exe -m src.rag.store search "a detective uncovers a conspiracy" --kind summary --k 5
```

Expected: `build` prints "Indexed 1016 documents for 513 films (vote_average
>= 7.300)". `similar` prints "References for 8MM (tt0134273):" and five films
alternating summary and structure matches, none of them 8MM. `search` prints
five plot-matched films.
