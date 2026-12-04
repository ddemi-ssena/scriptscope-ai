"""Load MovieSum + TMDB data and merge them (Week 1)."""
import ast
import re
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import ValidationError

from src.schemas.screenplay import MovieMeta

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
MOVIESUM_SPLITS = ["train", "validation", "test"]
TMDB_FILE = "tmdb_train.parquet"
OUTPUT_FILE = "movies.parquet"

TMDB_LIST_COLUMNS = ["genres", "cast", "production_companies", "production_countries"]
MOVIE_NAME_PATTERN = r"^(?P<title>.+)_(?P<year>\d{4})$"

# Columns taken from each cleaned table into the merge (after TMDB renames).
MOVIESUM_COLUMNS = ["imdb_id", "year", "title_key", "split", "script", "summary"]
TMDB_COLUMNS = [
    "tmdb_id", "tmdb_year", "title_key", "title", "budget", "revenue",
    *TMDB_LIST_COLUMNS, "runtime", "vote_count", "vote_average", "popularity",
    "original_language", "director",
]
OUTPUT_COLUMNS = [
    "imdb_id", "tmdb_id", "title", "year", "split", "match_method", "script", "summary",
    "budget", "revenue", *TMDB_LIST_COLUMNS, "runtime", "vote_count", "vote_average",
    "popularity", "original_language", "director",
]
# Output columns that are MovieMeta fields, checked row by row.
META_FIELDS = [
    "imdb_id", "tmdb_id", "title", "year", "genres", "budget", "revenue",
    "vote_average", "vote_count",
]


def normalize_title(title: str) -> str:
    """Lowercase and strip punctuation so titles match across sources."""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def parse_list(value: object) -> list[str] | None:
    """Turn a list, or text holding a list literal, into a list of strings.

    Returns None for anything unparseable (missing values, non-list types,
    malformed text) so the caller can count it. Never raises.
    """
    if isinstance(value, (list, tuple, np.ndarray)):
        return [str(item) for item in value]
    if not isinstance(value, str):
        return None
    try:
        parsed = ast.literal_eval(value.strip())
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return None
    if not isinstance(parsed, list):
        return None
    return [str(item) for item in parsed]


def clean_tmdb(tmdb: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """De-duplicate TMDB rows, derive year and title_key, normalize money and lists."""
    df = tmdb.drop_duplicates()
    duplicate_rows = len(tmdb) - len(df)
    before = len(df)
    df = df.drop_duplicates(subset="id", keep="first").reset_index(drop=True)
    duplicate_ids = before - len(df)

    # A missing title, or one that normalizes to "" (e.g. "!!!"), could only
    # produce an empty title_key that falsely matches other films: drop and count.
    title_key = df["title"].fillna("").astype(str).map(normalize_title)
    has_title = title_key != ""
    df = df[has_title].copy()
    df["title_key"] = title_key[has_title]
    df = df.reset_index(drop=True)

    release = pd.to_datetime(df["release_date"], format="%Y-%m-%d", errors="coerce")
    df["year"] = release.dt.year.astype("Int64")

    for column in ["budget", "revenue"]:
        df[column] = df[column].astype("Int64").replace(0, pd.NA)

    malformed = 0
    for column in TMDB_LIST_COLUMNS:
        parsed = df[column].map(parse_list)
        malformed += int(parsed.isna().sum())
        df[column] = parsed.map(lambda value: [] if value is None else value)

    counts = {
        "tmdb_duplicate_rows": duplicate_rows,
        "tmdb_duplicate_ids": duplicate_ids,
        "tmdb_rows_without_title": int((~has_title).sum()),
        "tmdb_rows_without_year": int(df["year"].isna().sum()),
        "tmdb_malformed_list_cells": malformed,
    }
    return df, counts


def clean_moviesum(moviesum: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Split `movie_name` (`Title_YYYY`) into title and year; skip and count misfits.

    A name also counts as a misfit when its title normalizes to an empty title_key.
    """
    parts = moviesum["movie_name"].str.extract(MOVIE_NAME_PATTERN)
    title_key = parts["title"].fillna("").map(normalize_title)
    valid = parts["year"].notna() & (title_key != "")
    df = moviesum[valid].copy()
    df["title"] = parts.loc[valid, "title"]
    df["year"] = parts.loc[valid, "year"].astype("Int64")
    df["title_key"] = title_key[valid]
    df = df.reset_index(drop=True)
    return df, {"moviesum_bad_movie_name": int((~valid).sum())}


def merge_moviesum_tmdb(
    moviesum: pd.DataFrame, tmdb: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Match cleaned MovieSum rows to cleaned TMDB rows on title_key + year.

    Exact year first; only rows with no exact candidate fall back to year ±1.
    Rows with several TMDB candidates at their stage are dropped as ambiguous.
    Output has one row per imdb_id: `title` from TMDB, `year` from MovieSum.
    """
    # Explicit column selection: title_key is the only shared column, so the
    # join can never produce _x/_y suffixes. MovieSum's own title is not kept.
    ms = moviesum[MOVIESUM_COLUMNS].reset_index(drop=True)
    ms["row"] = range(len(ms))
    tm = tmdb.rename(columns={"id": "tmdb_id", "year": "tmdb_year"})[TMDB_COLUMNS]
    tm = tm[tm["tmdb_year"].notna()]

    pairs = ms.merge(tm, on="title_key", how="inner")
    gap = (pairs["year"] - pairs["tmdb_year"]).abs()
    exact = pairs[gap == 0].assign(match_method="exact")
    fallback = pairs[(gap == 1) & ~pairs["row"].isin(exact["row"])]
    fallback = fallback.assign(match_method="year_pm1")
    candidates = pd.concat([exact, fallback], ignore_index=True)

    n_candidates = candidates.groupby("row")["tmdb_id"].transform("nunique")
    ambiguous = int(candidates.loc[n_candidates > 1, "row"].nunique())
    matched = candidates[n_candidates == 1]
    unmatched = len(ms) - matched["row"].nunique() - ambiguous

    # One row per imdb_id: prefer exact over year_pm1, then original row order.
    matched = matched.assign(method_rank=(matched["match_method"] != "exact").astype(int))
    matched = matched.sort_values(["method_rank", "row"])
    deduped = matched.drop_duplicates("imdb_id", keep="first")
    duplicates_removed = len(matched) - len(deduped)

    out = deduped.sort_values("row")[OUTPUT_COLUMNS].reset_index(drop=True)
    validate_movie_meta(out)

    report = {
        "exact": int((out["match_method"] == "exact").sum()),
        "year_pm1": int((out["match_method"] == "year_pm1").sum()),
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "duplicate_imdb_rows_removed": duplicates_removed,
        "final_rows": len(out),
    }
    return out, report


def validate_movie_meta(movies: pd.DataFrame) -> None:
    """Build a MovieMeta from every row; raise naming the imdb_id on failure."""
    for record in movies[META_FIELDS].to_dict("records"):
        fields = {key: (None if value is pd.NA else value) for key, value in record.items()}
        try:
            MovieMeta(**fields)
        except ValidationError as error:
            raise ValueError(f"Merged row {fields['imdb_id']} is not a valid MovieMeta: {error}") from error


def read_raw(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run `python data/download_dataset.py` to download the raw data."
        )
    return pd.read_parquet(path)


def main() -> None:
    """Read data/raw, clean and merge, write data/processed/movies.parquet, print the report."""
    moviesum_raw = pd.concat(
        [
            read_raw(RAW_DIR / f"moviesum_{split}.parquet").assign(split=split)
            for split in MOVIESUM_SPLITS
        ],
        ignore_index=True,
    )
    tmdb_raw = read_raw(RAW_DIR / TMDB_FILE)

    tmdb, tmdb_counts = clean_tmdb(tmdb_raw)
    moviesum, moviesum_counts = clean_moviesum(moviesum_raw)
    movies, merge_counts = merge_moviesum_tmdb(moviesum, tmdb)

    output = PROCESSED_DIR / OUTPUT_FILE
    output.parent.mkdir(parents=True, exist_ok=True)
    movies.to_parquet(output, index=False)

    print(f"Wrote {len(movies)} films to {output}")
    for name, count in {**tmdb_counts, **moviesum_counts, **merge_counts}.items():
        print(f"  {name}: {count}")


if __name__ == "__main__":
    main()
