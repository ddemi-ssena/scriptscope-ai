# ScriptScope - Project Overview

<!-- blueprint:source-hash 81fe246a1e620d0fda5c768d16d98980f507f1675de312e0da2a84d3696a8070 -->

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

## Data model

pydantic v2 models in `src/schemas/`. Existing models are locked; the ones
marked _proposed_ are derived from features and get finalized in their
feature's spec.

### Scene (exists)

- `index` (int) - 0-based position in the script
- `heading` (str) - slugline, e.g. `INT. KITCHEN - NIGHT`
- `text` (str) - scene body
- > TODO: plan says "metadata"; fields not defined (e.g. location, time of day,
  > characters present). Feature 4 needs per-scene character names.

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
- **Plain-text characters:** `Scene.characters` is filled for MovieSum XML
  (Feature 2) but stays empty for plain-text scripts; uploads need cue
  detection before Feature 4 can graph them.
- **PDF input (Feature 8):** PDF-to-text extraction is not in the stack.
- **Dependencies:** networkx, xgboost, shap, LLM SDK, vector store, FastAPI
  are not yet in `requirements.txt`; add each with its feature.
- **Name:** plans say "ScriptScope"; repo folder, `AGENTS.md`, and `README.md`
  use `scripscope-ai`.
