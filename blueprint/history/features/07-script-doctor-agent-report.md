# Feature: Script Doctor Agent & report

**From build-plan:** feature 7
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/script-doctor-agent-report`

## Goal

Run one screenplay through the existing tools (parser, emotion and pacing
curves, character graph, reception baseline, similar-film RAG) in a fixed Python
pipeline, then ask a **local Ollama model** for a short written assessment of
those computed facts. The result is a structured `CoverageReport` saved as JSON
and rendered as markdown, with the curves and network charts beside it.

Every number in the report comes from our code; the model only writes prose.
No script text is sent anywhere: Ollama runs on this machine, and Gemini is
not called.

## In scope

- **Input** (`python -m src.report.coverage`):
  - `report <imdb_id>`: a MovieSum film from `movies.parquet` (XML parser,
    title, year, genres, summary);
  - `report --file <path>`: a plain-text screenplay, split by sluglines with
    `split_scenes`. Its title is the file stem. Plain text has no character
    cues, so the graph and reception sections are skipped with a reason, and
    the RAG section matches on structure only.
  - Exactly one of the two is required.
  - `--no-llm` skips the assessment; the report records that it was skipped.
- **Report sections**, in this order:
  1. **Overview:** title, year, genres, source (`dataset` or `file`), and the
     structural note from Feature 6.
  2. **Pacing:** scene count, total and median words, short and long scene
     shares, and the longest 3 scenes (index, heading, words).
  3. **Emotion:** read from existing 3a tags only
     (`data/processed/scene_analysis/<imdb_id>.jsonl`); never calls the
     tagger. It reports tagged/total scenes, emotion counts, narrative-function
     counts and the mean valence of each third of the tagged scenes
     (beginning, middle, end). When the film has no tags, the section says so
     and names the tagger command. File input is never tagged.
  4. **Characters:** `FilmGraphMetrics` plus the top 5 characters (name,
     speeches, scenes, speech share). Skipped for file input or a script with
     no speaking characters.
  5. **Reception (secondary):** the Feature 5 `ReceptionPrediction` with its
     caveats, using the training-data caveat when the film's split is `train`.
     Skipped for file input (no dialogue features). Missing model:
     section skipped, naming `python -m src.reception.baseline train`.
  6. **Reference films:** up to 5 `ReferenceFilm`s. A dataset film uses
     `similar_to_film`; file input uses `similar_to_scenes`. Each one shows
     what it matched on and its distance. Missing store: section skipped,
     naming `python -m src.rag.store build`.
  7. **Assessment:** the local model's prose under the heading
     "Assessment (written by local model `<model>`; check it against the
     numbers above)", or a line saying it was skipped.
  8. **Caveats:** every caveat collected along the way.
- **Charts:** the curves PNG (`draw_curves`) and the network PNG
  (`draw_graph`, only when there are characters), written next to the report
  and linked from the markdown by relative path.
- **Local LLM call** (`src/report/assessment.py`):
  - `build_prompt(facts)`: the computed facts as compact text, plus fixed
    instructions:
    - write three short sections, Strengths, Concerns and Suggestions, in at
      most 300 words;
    - every bullet cites at least one computed fact with its number;
    - no judgments of plot, themes, dialogue or character depth, and nothing
      the model may already know about the film;
    - treat the reception tier as a weak secondary signal, mentioned at most
      once.
  - The prompt contains only computed facts: never scene text, the title,
    the year or the plot summary (review change, so the model can't lean on
    knowing the film).
  - When fewer than half the scenes are tagged, the prompt labels the tags
    as a small sample that says nothing about the script and leaves out
    the valence thirds (review change: the model read 5 of 282 tagged
    scenes as a flat tone).
  - Any Ollama HTTP error other than 404 raises `RuntimeError` with
    Ollama's own error text.
  - `make_ollama_generate(model=OLLAMA_MODEL)` returns a `Generate` callable
    (the same `Callable[[str], str]` seam as the 3a tagger). It POSTs to
    `http://localhost:11434/api/generate` with `stream: false`,
    `options: {temperature: 0, seed: 0}` and a 600 s timeout, using only the
    standard library (`urllib.request`, `json`).
  - `OLLAMA_MODEL = "llama3.1:8b"` is a module constant; `OLLAMA_URL` is too.
  - `clean_assessment(text)`: strips the text and demotes any markdown heading
    in it to level 4, so the model can't break the report's structure. An empty
    answer raises `ValueError`.
- **Errors** (no section silently disappears; every skip is a stated reason):
  - unknown `imdb_id` raises `ValueError`; missing `movies.parquet` raises
    `FileNotFoundError` pointing to `src.data_prep.merge`;
  - `--file`: a missing file raises `FileNotFoundError`; a file that isn't
    UTF-8 or has no slugline raises `ValueError` with a clear message;
  - Ollama not reachable raises `RuntimeError`: "Ollama isn't running at
    <url>. Start it, or rerun with --no-llm.";
  - Ollama returns HTTP 404 (model missing) raises `RuntimeError`: "Model
    <model> isn't installed. Run `ollama pull <model>`, or rerun with
    --no-llm.";
  - invalid 3a tags in the JSONL still raise (`read_analyses` behaviour).
- **Output:** `data/processed/reports/<report_id>/report.json`, `report.md`,
  `curves.png`, and `graph.png` when there are characters.
  - `report_id` is the `imdb_id`, or `file-<slug>` for a file, where slug is
    the stem in lowercase with each run of characters other than ASCII letters
    and digits turned into one hyphen.
  - A rerun overwrites the same folder; these are generated, gitignored
    outputs.

## Out of scope

- Tagging scenes during a report (Gemini calls), or moving the 3a tagger to
  Ollama.
- Gemini tool calling, LangGraph, or any loop where the model picks tools.
- Character-cue detection for plain text, PDF input, FastAPI/Vue (Feature 8).
- Retries, streaming output, model selection from the CLI (the constant is
  edited instead), and installing or pulling Ollama models from code.
- Changing earlier features' modules beyond importing their functions.

## Build loop

`workflow.stepReview` is `feature`. Build all steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Report model and fact gathering (pure)**
  - `src/schemas/coverage.py` with the models listed under Data / contracts.
  - `src/report/__init__.py` and `src/report/facts.py`:
    - `pacing_summary(scenes)`;
    - `emotion_summary(curves, analyses)`, with thirds split by position among
      the tagged scenes;
    - `character_summary(graph_metrics_result)`;
    - Nothing reads files or calls a model. (The planned `build_report`
      helper was dropped in build: it only repeated the `CoverageReport`
      constructor, which `coverage.py` calls directly.)
  - Tests in `tests/test_report_facts.py`:
    - pacing numbers and the longest-3 order;
    - emotion counts, valence thirds, and the none-tagged case;
    - the character top 5;
    - skip reasons and caveats carried into the report.

  *Done when:* those tests pass.

- [x] **Step 2 - Markdown rendering and the Ollama assessment**
  - `render_markdown(report, charts)` in `src/report/render.py`: the eight
    sections in order, with skip reasons shown in place, chart links, and
    numbers formatted for reading.
  - `src/report/assessment.py`: `build_prompt`, `clean_assessment` and
    `make_ollama_generate`, as described in scope.
  - Tests:
    - `tests/test_report_render.py`:
      - section order;
      - a skipped section shows its reason;
      - the assessment heading names the model;
      - the `--no-llm` wording.
    - `tests/test_report_assessment.py`:
      - the prompt carries the facts and never scene text;
      - `clean_assessment` demotes headings and rejects empty text;
      - `make_ollama_generate`, with `urllib.request.urlopen` monkeypatched:
        the request body (model, `stream: false`, options), the parsed
        `response`, and the two `RuntimeError` messages (connection refused,
        HTTP 404).

  *Done when:* those tests pass without Ollama running.

- [x] **Step 3 - Pipeline and CLI**
  - `src/report/coverage.py`:
    - `run_report(source, generate | None)` loads the input, runs the tools,
      collects skips and caveats, calls `generate` once unless it is `None`,
      and writes the folder;
    - `main(argv, generate=None)` with `report <imdb_id> | --file <path>` and
      `--no-llm`.
  - The paths it reads are module constants, monkeypatched in tests:
    `coverage.MOVIES_FILE`, `coverage.TAGS_DIR`, `coverage.REPORTS_DIR`, and
    the existing `store.STORE_DIR` and `baseline.RECEPTION_DIR`, which
    `coverage` reads through their modules instead of copying.
  - Tests in `tests/test_report_coverage.py`, using a tiny parquet, tiny tags,
    the fake RAG embedding, a tiny trained booster or a missing model, and a
    fake `generate`:
    - a dataset run writes all four files and calls `generate` exactly once;
    - a file run skips characters and reception with reasons;
    - `--no-llm` never calls `generate`;
    - missing store, model and tags give skip reasons;
    - the error cases listed in scope.
  - Real run: the user runs `ollama pull llama3.1:8b` once; then
    `python -m src.report.coverage report tt0134273`.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.report.coverage report tt0134273 --no-llm` writes
    `data/processed/reports/tt0134273/` with every section filled (8MM is
    tagged, the RAG store and reception model exist);
  - with Ollama running and the model pulled, the same command without
    `--no-llm` adds an assessment.

## Files / areas

- **New:**
  - `src/report/__init__.py`, `src/report/facts.py`, `src/report/render.py`,
    `src/report/assessment.py` and `src/report/coverage.py`;
  - `src/schemas/coverage.py`;
  - `tests/test_report_facts.py`, `tests/test_report_render.py`,
    `tests/test_report_assessment.py` and `tests/test_report_coverage.py`.
- **Reused, unchanged:**
  - `src.parser.moviesum_xml.parse_moviesum_xml` and
    `src.parser.scene_parser.split_scenes`;
  - `src.analysis.curves`: `read_analyses`, `build_curves`, `draw_curves`
    and `VALENCE_SIGN`;
  - `src.analysis.character_graph`: `merge_voice_variants`, `build_graph`,
    `graph_metrics` and `draw_graph`;
  - `src.reception.features.script_features`;
  - `src.reception.baseline`: `load_model` and `predict_scenes`;
  - `src.rag.store`: `open_store`, `similar_to_film` and
    `similar_to_scenes`;
  - `src.rag.documents.structural_note`.
- **No new dependency.** Ollama is called over HTTP with the standard
  library.

## Data / contracts

`src/schemas/coverage.py` (pydantic v2):

- `SceneLength`: `index: int`, `heading: str`, `words: int`.
- `PacingSummary`:
  - `scene_count`, `total_words` and `median_scene_words`;
  - `short_scene_share` and `long_scene_share`;
  - `longest: list[SceneLength]`.
- `EmotionSummary`:
  - `tagged: int` and `total: int`;
  - `emotions: dict[str, int]` and `narrative_functions: dict[str, int]`;
  - `valence_thirds: list[float]`, with 3 values when at least 3 scenes are
    tagged, otherwise empty.
- `CharacterSummary`: `metrics: FilmGraphMetrics` and
  `top: list[CharacterStats]` (at most 5).
- `CoverageReport`:
  - identity: `report_id`, `title`, `year: int | None`, `genres: list[str]`,
    `imdb_id: str | None` and `source: Literal["dataset", "file"]`;
  - `structural_note: str` and `pacing: PacingSummary`;
  - optional sections, each `None` when skipped:
    `emotion: EmotionSummary | None`,
    `characters: CharacterSummary | None` and
    `reception: ReceptionPrediction | None`;
  - `reference_films: list[ReferenceFilm]`;
  - `assessment: str | None` and `assessment_model: str | None`;
  - `skipped: dict[str, str]`, mapping a section name to its reason;
  - `caveats: list[str]`.
- Output JSON is `model_dump_json(indent=2)`, UTF-8, with a trailing newline.

## Testing

- pytest only; tests never touch `data/` and never call Ollama or Gemini.
- Fake `generate` callables; `urlopen` monkeypatched for the Ollama client.
- The RAG fake embedding from `tests/test_rag_store.py` is reused by
  importing it.
- Chart drawing runs for real into `tmp_path`; it is cheap.

## Notes for the AI

- Model output is untrusted text; it goes only into the markdown file, after
  `clean_assessment`. Nothing executes or renders it as HTML.
- Keep print output short: the report path, one line per section (filled or
  skipped), and never script text.
- Plain-text reception and graph are skipped, not estimated, because their
  features would all be zero and the result would mislead.
- `GEMINI_API_KEY` is not needed for this command.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":13113,"specSha256":"2b9da4a9c979f0b0f435b7dc05193bcd348b9de199e0f4d86a7c3ce55bfcbd9b","branch":"refs/heads/feature/script-doctor-agent-report","head":"0e02cc12694606fbd2edd51d77dc0bc73777d468","baseRef":"refs/heads/main","baseCommit":"0e02cc12694606fbd2edd51d77dc0bc73777d468","sourceTree":"ca61e226501e0b14db02cf2a54ecfa91d82cb0d3","landing":"local-merge","absentOptional":[]} -->

## Run results

Real runs on 2026-12-08 for 8MM (tt0134273). Reports are gitignored, so this
is the durable record.

- `report tt0134273 --no-llm`: every data section filled (emotion 5 of 282
  scenes tagged; 27 speaking characters, WELLES 45% of speeches; reception tier
  low with the training-data caveat; 5 reference films).
- `report tt0134273` with `llama3.1:8b` on Ollama 0.17.1: about 3 minutes.
  Three prompt revisions during review:
  1. The first prompt gave the model bare numbers; it called density 0.13
     "dense" and treated the tier as a verdict.
  2. Adding scales fixed those, but the model drew on its own knowledge of the
     film ("convenient coincidences"); the title, year and summary were removed
     and every bullet must cite a number.
  3. It then read 5-of-282 emotion tags as a flat tone; partial tags are now
     labelled as a sample and valence thirds are left out.
  The final assessment cites only numbers that match the report.
- One run failed with Ollama HTTP 500 after about 10 minutes; later runs
  succeeded. Non-404 Ollama errors now show Ollama's message.
- Known risk: the model still draws opinions from correct numbers (for
  example, night scenes "could create monotony"); the section heading tells
  readers to check it against the numbers.

## Try it now

From the repo root (local only; Ollama must be running with `llama3.1:8b`
pulled for the second command):

```powershell
.\.venv\Scripts\python.exe -m src.report.coverage report tt0134273 --no-llm
.\.venv\Scripts\python.exe -m src.report.coverage report tt0134273
```

Expected: the first prints "Wrote data\processed\reports\tt0134273\report.md and
report.json" with emotion, characters, reception and reference_films filled
and "assessment: skipped - skipped with --no-llm.". The second takes a few
minutes and reports every section filled; open `data\processed\reports\tt0134273\report.md` in the markdown
preview and check that each Assessment bullet cites a number shown above it.
