# scripscope-ai

A Python pipeline for screenplay analysis: merges MovieSum screenplays with TMDB
metadata and parses screenplay text into scenes.

## Setup

```bash
python -m venv .venv
pip install -r requirements.txt
```

## Commands

- Test: `python -m pytest`

Datasets go in `data/raw/` (gitignored); outputs are written to `data/processed/`.
