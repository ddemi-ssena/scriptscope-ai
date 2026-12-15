# ScriptScope - Project Overview

<!-- blueprint:source-hash 503d855f71912cb7a572964cbe82598950a347b2bf89621686c9e6450b68effd -->

> Local Python pipeline that turns a screenplay draft into a structured script
> coverage report: scene/pacing signals, emotional arc, character interactions,
> similar reference films, and a secondary explainable reception-tier estimate.

## Problem

Judging a screenplay's commercial and audience potential early is subjective and
risky: producers face financial uncertainty and writers get slow, inconsistent
feedback. ScriptScope produces structured, transparent coverage from the draft
text. The reception estimate is a secondary high/medium/low tier with SHAP
explanations, never an exact box-office prediction from text alone.

## Users

- **Primary (v1):** screenwriters, script editors, indie producers/developers
  wanting structured coverage and story diagnostics on drafts
- **Later:** production companies, script workshops, content platforms,
  especially for Turkish film/series scripts once pilot data exists

## Usage model

- Local, single-user MVP on developer machines; no accounts or auth
- Dataset scale: ~1,000-1,500 matched films (2-3 day cleaning buffer in Week 1)
- Benchmark: 50-100 manually labeled scenes, kept separate from inference code
- Verify on small samples before full-dataset batches
- **Non-requirements (v1):** deep-learning box-office revenue regression,
  Turkish-language script NLP, multi-user accounts/auth, cloud DB sync, billing,
  scraping or commercially training on copyrighted scripts (e.g. IMSDb)

## Features

In build-plan order. Headline: **7. Script Doctor Agent & report**.

1. **Dataset merge & cleaning** - join MovieSum + TMDB on normalized title +
   release year (±1 year fallback), keyed by MovieSum `imdb_id`; normalize
   fields/budgets, save a clean ~1,000-1,500 film dataset.
2. **Screenplay scene parser** - split script text into `Scene`s from
   sluglines, with pytest coverage on standard and noisy sluglines.
3. **Scene emotion & pacing analysis** - split into:
   - 3a. **LLM scene tagger** - Gemini tags each scene's emotion and narrative
     function into `SceneAnalysis`.
   - 3b. **Emotion benchmark** - 50-100 hand-labeled scenes; tagger agreement,
     kept separate from inference code.
   - 3c. **Emotion & pacing curves** - per-scene curves for a film.
4. **Character interaction graph** - NetworkX co-occurrence/interaction graph
   plus basic speaking/structure metrics.
5. **Reception baseline & SHAP** - XGBoost high/medium/low reception-tier
   classifier with SHAP explanations and explicit data caveats (secondary).
6. **Similar-film RAG store** - index successful films' scene summaries and
   structural notes in a local vector store for structural references.
7. **Script Doctor Agent & report** - orchestrate parser, emotion/graph tools,
   and RAG retrieval into a markdown/structured coverage report.
8. **Local coverage demo UI** - FastAPI + Vue: upload a script/PDF, run
   analysis, view charts and the report.
9. **Local Ollama scene tagger** - a local Ollama backend for the scene tagger
   (same `SceneAnalysis` output, no scene text leaves the machine), scored on
   the 60-scene emotion benchmark next to Gemini; used to tag full films when
   its agreement holds up.
10. **Plain-text character cues** - detect speaker cues (capitalised name lines,
    `(V.O.)`/`(CONT'D)` variants merged) in plain-text and PDF uploads, so the
    character graph, reception tier and norms comparison run for user drafts;
    cue agreement measured against MovieSum XML characters.
11. **Tagged sample corpus** - tag a tier-balanced sample of ~150-200 dataset
    films so emotion data exists beyond a single film. Split into:
    - 11a. **Transformer emotion benchmark** - score a local GoEmotions-style
      transformer classifier (Ekman 6 + neutral) on the 60 benchmark scenes
      next to Gemini and Ollama, to choose the corpus emotion backend (the
      free Gemini tier allows 20 requests a day).
    - 11c. **Larger local model benchmark** (built before 11b) - let the
      Ollama backend take a model name, with separate tag and report files
      per model, and score a 14B-class local model (12 GB+ NVIDIA GPU) on the
      60 benchmark scenes next to llama3.1:8b and Gemini, to see whether free
      local tagging can replace Gemini for 11b.
    - 11b. **Corpus tagging** - tag the sample with the backend chosen in 11a
      and 11c, resumable across runs.
12. **Emotion arc features** - per-film arc summary (per-act valence means,
    turning points, ending direction, emotion diversity, narrative-function
    shares) added to the highly-rated-film norms and RAG structural notes.
    - 12a. **Arc summary and norms** - arc summary for tagged films, arc norms
      from tagged highly rated films, and an arc comparison in the coverage
      report for tagged dataset films.
    - 12b. **Arc in RAG notes** - an arc sentence in the structural notes of
      tagged films for arc-aware similar-film search.
13. **Draft emotion tagging** - tag an uploaded draft's scenes with a
    writer-chosen backend (none by default, local Ollama, or Gemini with a
    privacy warning) so drafts get the emotion curve, arc comparison and
    arc-aware similar films; tags stay in the job folder, never the corpus.
    - 13a. **Draft tagging in the report** - `--tagger none|ollama|gemini` on
      the coverage report for `--file` drafts; tags go to the report folder;
      a partial run still reports, noting the tagged share.
    - 13b. **Draft tagging in the demo UI** - tagger choice with the Gemini
      privacy warning on the upload form, and a scene progress count.

## Data model

pydantic v2 models in `src/schemas/`. Existing models are locked; the ones
marked _proposed_ are derived from features and get finalized in their
feature's spec.

### Scene (exists)

- `index` (int) - 0-based position in the script
- `heading` (str) - slugline, e.g. `INT. KITCHEN - NIGHT`
- `text` (str) - scene body
- `characters` (list[str]) - speaking characters in first-appearance order
- `speech_counts` (dict[str, int]) - speeches (character cues) per character;
  from MovieSum XML tags, or from layout cues for plain text (Feature 10)

### MovieMeta (exists)

- `title` (str), `year` (int | None), `tmdb_id` (int | None),
  `genres` (list[str])
- Needs for Features 1 and 5 (_proposed_, all optional so user-uploaded
  scripts without dataset IDs still validate): `imdb_id` (str | None),
  `budget` (int | None), `revenue` (int | None), TMDB reception signals (e.g.
  vote average/count)
- Identity in the merged dataset: MovieSum `imdb_id` is the unique film key;
  `tmdb_id` is an attribute. The TMDB source has no IMDb ID, so the join is
  normalized title + release year, with a ±1 year fallback.

### Screenplay (exists)

- `meta` (MovieMeta), `scenes` (list[Scene]) - one screenplay, many scenes

### SceneAnalysis (_proposed_, Feature 3)

- `scene_index` (int) -> `Scene.index`
- `emotion` - GoEmotions Ekman grouping: `anger` | `disgust` | `fear` |
  `joy` | `sadness` | `surprise` | `neutral`
- `intensity` (float)
- `narrative_function` - scene purpose: `setup` | `conflict` | `revelation` |
  `decision` | `action` | `transition` | `resolution`

### CharacterGraph (_proposed_, Feature 4)

- NetworkX graph: nodes = characters (speaking line count, scene count),
  edges = co-occurrence weight (shared scenes)

### ReceptionPrediction (_proposed_, Feature 5)

- `tier` (`high` | `medium` | `low`), `probabilities` (dict[str, float]),
  `shap_top_features` (list of name/contribution pairs), `caveats` (list[str])

### CoverageReport (_proposed_, Feature 7)

- `screenplay` meta, pacing/emotion summary, character graph metrics,
  `reference_films` (list of retrieved titles + reasons), optional
  `ReceptionPrediction`, `caveats`; rendered to markdown

### Local storage (gitignored)

- `data/raw/` - MovieSum, TMDB inputs
- `data/processed/` - merged clean dataset, labeled benchmark scenes, vector
  index, generated reports/charts
- `.env` - API keys

## Tech stack

- **Python + `.venv`** - all pipeline code
- **pandas** - dataset merge and cleaning
- **pydantic v2** - data contract between stages
- **pytest** - unit tests (`python -m pytest`)
- **networkx** - character interaction graph
- **xgboost + shap** - reception-tier baseline and explanations
- **LLM: Google Gemini or local Ollama** - scene tagging (Gemini in Feature
  3a, Ollama added in Feature 9); both scored on the emotion benchmark
- **Local transformer emotion classifier (`transformers`)** - scored on the
  same benchmark (Feature 11a); optional, outside `requirements.txt`
- **Local LLM: Ollama** - Script Doctor report prose (Feature 7) and the
  optional local tagger (Feature 9); scripts stay on the machine
- **Chroma** - local vector store for RAG
- **Fixed Python tool pipeline** - agent orchestration (no LangGraph)
- **FastAPI + Vue** - Week 4 local demo only

## Monetization

Not in v1 (free, local). Later: per-report credits or writer/workshop
subscriptions, B2B coverage workflows; pilot feedback and TÜBİTAK BİGG after
MVP validation.

## UI/UX

Clean, focused coverage workspace (Feature 8):

- Upload a screenplay/draft and trigger analysis
- View emotion/pacing curve and character network graph
- Read the coverage report beside them, with cited reference films and model
  caveats

> TODO: FastAPI endpoints and Vue screens are not specified yet.

## Deployment

- v1 runs locally only: `.venv` + `pytest` for the pipeline; FastAPI + Vue
  served locally for the demo
- Env vars: `GEMINI_API_KEY`; `DATABASE_URL` only if pgvector is chosen
- > TODO: hosting, build/start commands, health check, workers, and domain are
  > deferred until after the local MVP stabilizes

## Open questions

- **Reception tier labels:** how high/medium/low is derived from TMDB data
  (revenue/budget ratio, vote average, thresholds) is undefined.
- **"Successful films" for RAG (Feature 6):** selection criterion undefined.
- **Plan drift:** project-plan.md section 3 does not list Features 9-12
  (Ollama tagger, plain-text cues, tagged corpus, arc features); only the
  build plan and the section 5 stack mention them.
- **PDF input (Feature 8):** PDF-to-text extraction is not in the plan's stack.
- **Name:** plans say "ScriptScope"; repo folder, `AGENTS.md`, and `README.md`
  use `scripscope-ai`.
