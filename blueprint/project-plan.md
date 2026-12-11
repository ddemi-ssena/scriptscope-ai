# Project Plan — ScriptScope

## 1. Problem - What problem are we solving?
Evaluating a screenplay's commercial and audience potential early in development is subjective and risky, leaving producers with financial uncertainty and screenwriters with slow, inconsistent feedback. ScriptScope analyzes a screenplay draft to produce a structured **script coverage report**—covering scene/pacing signals, emotional arc, character interaction patterns, and similar reference films—paired with a transparent secondary reception tier estimate (high/medium/low with SHAP explanations) rather than claiming exact box-office prediction from text alone.

## 2. Users - Who is this for?
Primary: Screenwriters, script editors, and indie producers/developers who want structured coverage feedback and story diagnostics on drafts. Secondary (later product direction): Film/TV production companies, script workshops, and content platforms, especially for Turkish film and series scripts once pilot data/partnerships exist.

## 3. Features - What does the MVP need?
- Parse screenplays into structured scenes (`index`, `heading`, `text`, metadata) with `pytest` tests
- Join and clean `MovieSum` and `TMDB` metadata on normalized title + release year with a ±1 year fallback, keeping MovieSum `imdb_id` as the unique film key and `tmdb_id` as an attribute (~1,000–1,500 target films with cleaning buffer)
- Tag scene-level emotion (GoEmotions Ekman grouping: anger, disgust, fear, joy, sadness, surprise, neutral) and narrative function (scene purpose: setup, conflict, revelation, decision, action, transition, resolution) via LLM and benchmark against 50–100 manually labeled scenes
- Generate emotion/pacing curves and a character interaction graph (`NetworkX`)
- Retrieve similar-film structural references via RAG over a vector store
- Run a Script Doctor Agent workflow that outputs a markdown/structured coverage report
- Train a secondary `XGBoost` + `SHAP` baseline classifier for high/medium/low reception tiers

## 4. Data - What are we storing?
- In repo (`src/`, `tests/`, `pytest.ini`, `requirements.txt`): Pydantic schemas (`Screenplay`, `Scene`, `MovieMeta`), parsing/cleaning/analysis/agent code, and unit tests
- Local/git-ignored (`data/raw`, `data/processed`, `.env`): raw and merged `MovieSum` + `TMDB` datasets, 50–100 manually labeled benchmark scenes, local vector DB index, and generated coverage reports/charts (avoiding copyrighted scripts like IMSDb for commercial training)

## 5. Tech - What stack are we using?
- Python (`.venv`), `pandas`, `pydantic>=2`, `pytest>=7`, `networkx`, `xgboost`, `shap`
- LLMs: Google Gemini or a local `Ollama` model for scene tagging (both scored on the emotion benchmark), plus a local transformer emotion classifier (`transformers`) scored on the same benchmark; a local `Ollama` model for the Script Doctor report's assessment prose (scripts stay on the machine) + local `Chroma` vector store + agent orchestration as a fixed Python tool pipeline (no `LangGraph`)
- Week 4 demo interface: `FastAPI` backend + lightweight `Vue` frontend

## 6. Monetize - How will this make money?
v1 is free and local to validate the coverage pipeline and demo. Later product directions (not v1): per-report credits or B2C/prosumer subscriptions for writers/workshops, and B2B coverage workflows for production houses/platforms—starting with pilot feedback and programs like TÜBİTAK BİGG (Stage 1) after MVP validation.

## 7. UI/UX - How should this look and feel?
Clean, focused coverage workspace: upload a screenplay/draft, run the analysis, and inspect clear visual diagnostics (emotion/pacing curve and character network graph) next to a readable coverage report citing similar reference films and explicit model caveats.

## 8. Deployment - Where and how will this ship?
- v1 runs locally on developer machines (`.venv` + `pytest` for core pipeline; `FastAPI` + `Vue` served locally for the Week 4 demo)
- Target hosting, build/start commands, health check paths, workers, and domain setup are not finalized for v1 (planned after local MVP stabilizes)
- Expected env vars (names only, values in `.env`): `GEMINI_API_KEY` (and `DATABASE_URL` only if `pgvector` is chosen over local `Chroma`)

## 9. Usage model and constraints (optional)
- Scale & operation: v1 is a local, single-user MVP; target dataset is ~1,000–1,500 matched films (with a 2–3 day data-cleaning buffer in Week 1), and benchmark evaluation uses 50–100 manually labeled scenes
- Explicit non-requirements in v1: deep-learning box-office revenue regression, Turkish-language script NLP (no public Turkish script dataset; requires pilot partner), multi-user accounts/auth, cloud billing, and scraping/using copyrighted scripts for commercial training