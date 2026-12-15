# Build Plan — ScriptScope

v1 is a local, single-user MVP focused on reliable data prep, scene-level story diagnostics, RAG-backed reference examples, and a script coverage report—starting with data & parsing, then story graphs/emotion, then ML/RAG/agent, and finally a local demo UI.

- [x] 1. **Dataset merge & cleaning** - join MovieSum and TMDB metadata on normalized title + release year (±1 year fallback; MovieSum `imdb_id` is the unique film key, `tmdb_id` an attribute), normalize fields/budgets, and save a clean ~1,000–1,500 film dataset with a cleaning buffer
- [x] 2. **Screenplay scene parser** - parse script text into structured scenes (`index`, `heading`, `text`, metadata) with `pytest` coverage on standard and noisy sluglines
- [x] 3. **Scene emotion & pacing analysis** - tag scene emotion and narrative function via LLM, benchmark against GoEmotions on 50–100 manually labeled scenes, and plot emotion/pacing curves
  - [x] 3a. **LLM scene tagger** - tag each scene's emotion (GoEmotions Ekman 6 + neutral) and narrative function (scene-purpose set) with Gemini into `SceneAnalysis` results
  - [x] 3b. **Emotion benchmark** - hand-label 50–100 scenes and measure the tagger's agreement with those labels, kept separate from inference code
  - [x] 3c. **Emotion & pacing curves** - plot per-scene emotion and pacing curves for a film
- [x] 4. **Character interaction graph** - build a `NetworkX` character co-occurrence/interaction graph and extract basic speaking/structure metrics
- [x] 5. **Reception baseline & SHAP** - train a secondary `XGBoost` classifier for high/medium/low reception tiers with `SHAP` feature explanations and clear data caveats
- [x] 6. **Similar-film RAG store** - index successful films' scene summaries and structural notes into a local vector store (`Chroma` or `pgvector`) to retrieve structural references
- [x] 7. **Script Doctor Agent & report** - orchestrate parsing, emotion/graph tools, and RAG retrieval to generate a structured script coverage report
- [x] 8. **Local coverage demo UI** - add a lightweight `FastAPI` + `Vue` interface to upload a script/PDF, trigger analysis, and view charts and the coverage report
- [x] 9. **Local Ollama scene tagger** - add a local `Ollama` backend to the scene tagger (same `SceneAnalysis` output, no scene text leaves the machine), score it on the 60-scene emotion benchmark next to Gemini, and use it to tag full films when its agreement holds up
- [x] 10. **Plain-text character cues** - detect speaker cues (uppercase name lines, with `(V.O.)`/`(CONT'D)` variants merged) in plain-text and PDF uploads so `Scene.characters` is filled and the character graph, reception tier and norms comparison run for user drafts; measure cue agreement against MovieSum XML characters
- [x] 11. **Tagged sample corpus** - tag a tier-balanced sample of ~150–200 dataset films so emotion data exists beyond a single film
  - [x] 11a. **Transformer emotion benchmark** - score a local GoEmotions-style transformer emotion classifier (Ekman 6 + neutral) on the 60 hand-labelled benchmark scenes next to Gemini and Ollama, to choose the emotion backend for the corpus (the free Gemini tier allows 20 requests a day)
  - [x] 11c. **Larger local model benchmark** - let the Ollama backend take a model name (separate tag and report files per model) and score a larger local model (14B class, run on a 12 GB+ NVIDIA GPU) on the 60 benchmark scenes next to llama3.1:8b and Gemini, to see whether free local tagging can replace Gemini for 11b
  - [x] 11b. **Corpus tagging** - tag the tier-balanced sample with the backend chosen in 11a, resumable across runs
- [x] 12. **Emotion arc features** - summarise each tagged film's valence/emotion arc (per-act means, turning points, ending direction, emotion diversity, narrative-function shares) and add them to the highly-rated-film norms and RAG structural notes
  - [x] 12a. **Arc summary and norms** - compute the arc summary for tagged films, add arc norms from tagged highly rated films, and compare a tagged dataset film's arc against them in the coverage report
  - [x] 12b. **Arc in RAG notes** - add an arc sentence to the RAG structural notes of tagged films so similar-film search can match on arc shape
- [ ] 13. **Draft emotion tagging** - tag an uploaded draft's scenes with a backend the writer chooses (none by default, local Ollama, or Gemini with a privacy warning) so drafts get the emotion curve, arc comparison and arc-aware similar films; tags stay in the job folder, never in the corpus
  - [x] 13a. **Draft tagging in the report** - a `--tagger none|ollama|gemini` option on the coverage report for `--file` drafts that tags the draft's scenes into the report folder and fills the emotion, arc and similar-film sections; a partial run (quota or error) still reports, with the tagged share noted
  - [ ] 13b. **Draft tagging in the demo UI** - a tagger choice with the Gemini privacy warning on the upload form, and a scene progress count in the job status

## Technical notes (v1)

- Keep external dependencies minimal and aligned with the `.venv` Python environment; verify small samples before running full-dataset batches
- Treat box-office/reception prediction strictly as a secondary, explainable baseline rather than a text-only box-office guarantee
- Keep benchmark evaluation (50–100 manually labeled scenes) separate from production/inference code

## Later (not v1)

Revisit after the local MVP works and pilot feedback or partnerships are in place:

- Turkish-language screenplay and TV series NLP (requires pilot partner data such as production houses or script workshops)
- Deep-learning continuous box-office revenue regression
- Multi-user accounts, authentication, cloud database sync, and paid plans/billing
- Commercial training on third-party copyrighted script repositories