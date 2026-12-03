"""Load MovieSum + TMDB data and merge them (Week 1)."""
import re
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")


def normalize_title(title: str) -> str:
    """Lowercase and strip punctuation so titles match across sources."""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def merge_moviesum_tmdb(moviesum: pd.DataFrame, tmdb: pd.DataFrame) -> pd.DataFrame:
    """TODO: join on normalized title (+ year) and write to PROCESSED_DIR."""
    raise NotImplementedError
