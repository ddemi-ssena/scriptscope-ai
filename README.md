# ScriptScope

**Structured, explainable script coverage from a screenplay draft, running locally.**

ScriptScope reads a screenplay and produces a coverage report: scene structure and
pacing, an emotion arc, a character interaction network, comparisons with highly
rated films, similar reference films and a secondary, explainable reception
estimate. Scene text never leaves the machine unless you choose the Gemini tagger.

![ScriptScope demo](docs/demo.png)

## Why

Judging a draft early is slow and subjective: writers wait weeks for inconsistent
notes and producers decide under financial uncertainty. ScriptScope gives fast,
transparent, numbers-backed diagnostics. It does **not** claim to predict box
office from text: the reception tier is a secondary signal with its caveats shown
next to it.

## Features

- **Dataset merge**: about 1,480 MovieSum screenplays joined with TMDB metadata on
  normalized title and release year (with a ±1 year fallback).
- **Scene parser**: splits plain text or MovieSum XML into scenes from sluglines.
  Tested on standard and noisy headings.
- **LLM scene tagger**: tags each scene's emotion (Ekman 6 + neutral), intensity and
  narrative function. Works with Google Gemini (with batching, retry and quota
  handling) or a local Ollama model.
- **Hand-labelled benchmark**: 60 scenes labelled by hand. Each tagger is scored
  against them with accuracy and Cohen's kappa ([results](#benchmark)).
- **Pacing and emotion curves**: words per scene, emotion and valence for each
  scene across the script.
- **Character network**: NetworkX co-occurrence graph, speech share and density.
- **Reception baseline**: an XGBoost classifier on script structure features that
  predicts the TMDB rating tier (high/medium/low), with SHAP explanations.
- **Similar-film retrieval (RAG)**: a Chroma vector store of film summaries and
  structural notes, used to cite reference films.
- **Script Doctor report**: a fixed pipeline that combines all of the above into
  Markdown and JSON. A local LLM can optionally write a short assessment from the
  computed facts.
- **Local demo UI**: FastAPI + Vue. Upload a `.txt`/`.pdf` draft or pick a
  dataset film, then read the report with its charts.

![Pacing, emotion and valence curves for 8MM (1999), all 282 scenes tagged by Gemini](docs/emotion-curves.png)

*Pacing, emotion and valence across all 282 scenes of 8MM (1999), tagged by
Gemini (`gemini-3.6-flash`, 15 scenes per request). Sadness gathers early on,
fear builds through the second half and leads the final third.*

<img src="docs/character-graph.png" alt="Character network for a dataset film" width="600">

## Architecture

```
screenplay (.txt / .pdf / MovieSum XML)
        │
        ▼
  scene parser ──► scene tagger (Gemini | Ollama) ──► pacing & emotion curves
        │                                                   │
        ├──► character graph (NetworkX) ────────────────────┤
        ├──► structure features ──► XGBoost + SHAP tier ────┤
        └──► Chroma RAG ──► reference films ────────────────┤
                                                            ▼
                                   Script Doctor coverage report (MD + JSON)
                                                            │
                                                            ▼
                                             FastAPI + Vue local demo
```

pydantic v2 models in `src/schemas/` define the data passed between stages.

## Benchmark

60 randomly sampled MovieSum scenes, labelled by hand, compared with each tagger's output:

| Tagger | Emotion accuracy | Emotion κ | Narrative function accuracy | Narrative function κ |
|---|---|---|---|---|
| Gemini, one scene per request | 0.817 | 0.764 | 0.583 | 0.489 |
| Gemini (`gemini-3.6-flash`), several scenes per request | 0.717 | 0.646 | 0.583 | 0.498 |
| Ollama `llama3.1:8b` (fully local) | 0.517 | 0.416 | 0.433 | 0.314 |
| Ollama `qwen2.5:14b` (fully local) | 0.600 | 0.515 | 0.333 | 0.194 |
| Transformer `j-hartmann/emotion-english-distilroberta-base` (local, emotion only) | 0.417 | 0.265 | - | - |

Findings: Gemini agrees with the human labels substantially on emotion. Batching
scenes saves quota but costs some emotion agreement. The local 8B model is
usable for privacy-first runs but is clearly weaker. A local 14B model
(`qwen2.5:14b`) improves emotion agreement but still trails Gemini, and does
worse on narrative function: it never labels a scene as action. Narrative function is harder
for every model. A local transformer emotion classifier is fast (about 0.3 s per
scene on CPU) but agrees least with the human labels, mostly reading neutral
scenes as fear and joyful ones as surprise.

**Reception baseline** (XGBoost, 1,176 train / 148 test films): test macro-F1 is
0.35. Accuracy is 0.37, lower than the 0.46 you get by always guessing the most
common tier. Script structure alone predicts audience rating poorly. The report
states this, and the tier is shown only as a secondary, explained signal.

## Quick start

Requires Python 3.12+. [Ollama](https://ollama.com) is optional and only needed
for local tagging and the written assessment.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest
```

Create a `.env` file with `GEMINI_API_KEY=...` if you want to use the Gemini tagger.

### Build the data

```bash
python data/download_dataset.py                 # MovieSum + TMDB from Hugging Face -> data/raw/
python -m src.data_prep.merge                   # -> data/processed/movies.parquet
python -m src.reception.baseline train          # reception model + report
python -m src.report.norms build                # "highly rated films" comparison norms
python -m src.rag.store build                   # local Chroma index
```

### Run

```bash
python -m src.analysis.scene_tagger tt0134273 --all --batch 15         # tag a film's scenes (Gemini)
python -m src.analysis.corpus sample                                 # draw the 150-film tier-balanced corpus
python -m src.analysis.corpus tag                                    # tag ~30 scenes per film; rerun daily (free quota)
python -m src.analysis.corpus status                                 # corpus progress, no requests
python -m src.report.coverage report tt0134273 --no-llm               # coverage report
python -m src.report.coverage report --file my_draft.txt --no-llm     # your own draft
python -m src.report.coverage report --file my_draft.txt --no-llm --tagger ollama  # tag its scenes locally
python -m src.report.coverage report --file my_draft.txt --no-llm --tagger gemini  # tag with Gemini (sends text)
python -m src.web.app                                                 # demo UI on http://127.0.0.1:8000
```

In the demo UI, "Scene emotions" on an uploaded script picks the same tagger
(None, Local Ollama, or Gemini with a warning that the text goes to Google) and
shows a scene count while it tags.

## Limitations

- English screenplays only. Turkish-language support is planned.
- In plain-text and PDF uploads, speakers are found from layout: a name in
  capitals on its own line, directly above the dialogue. Names written as
  `NAME:`, ending in a dot (`A.J.`) or with non-ASCII letters are missed. A
  PDF whose text loses blank lines can turn short capitalised headings into
  false speakers. Drafts with no cues skip the character and reception sections.
- A draft gets the emotion and arc sections only when it is tagged with
  `--tagger ollama` (local, slower and less accurate) or `--tagger gemini`
  (scene text is sent to Google; about 8 requests for a 110-scene draft, out of
  the free tier's 20 a day). Tags are saved in the draft's report folder.
- The reception tier estimates the TMDB audience rating, not box office, and is
  trained on about 1.2k mostly English-language studio films.

## Data and copyright

This repository contains code only. Screenplays (MovieSum) and metadata (TMDB) are
downloaded from Hugging Face into `data/raw/`, which is gitignored and not
redistributed. Their own licenses and terms apply.

## License

[MIT](LICENSE) © 2026 Sena Özişci
