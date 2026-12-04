import math

import numpy as np
import pandas as pd
import pytest

from src.data_prep import merge
from src.data_prep.merge import (
    OUTPUT_COLUMNS,
    clean_moviesum,
    clean_tmdb,
    merge_moviesum_tmdb,
    normalize_title,
    parse_list,
)
from src.schemas.screenplay import MovieMeta


def tmdb_row(**overrides):
    row = {
        "id": 1,
        "title": "Heat",
        "budget": 60_000_000,
        "revenue": 187_000_000,
        "genres": "['Action', 'Crime']",
        "release_date": "1995-12-15",
        "cast": "['Al Pacino']",
        "production_companies": "['Forward Pass']",
        "production_countries": "['United States of America']",
        "runtime": 170,
        "vote_count": 7000,
        "vote_average": 7.9,
        "popularity": 40.5,
        "original_language": "en",
        "director": "Michael Mann",
    }
    row.update(overrides)
    return row


def moviesum_row(movie_name, imdb_id, split="train"):
    return {
        "movie_name": movie_name,
        "imdb_id": imdb_id,
        "script": f"<script>{movie_name}</script>",
        "summary": f"summary of {movie_name}",
        "split": split,
    }


def run_merge(moviesum_rows, tmdb_rows):
    moviesum, _ = clean_moviesum(pd.DataFrame(moviesum_rows))
    tmdb, _ = clean_tmdb(pd.DataFrame(tmdb_rows))
    return merge_moviesum_tmdb(moviesum, tmdb)


def test_normalize_title():
    assert normalize_title("The Matrix: Reloaded ") == "the matrix reloaded"


def test_movie_meta_new_fields_are_optional():
    meta = MovieMeta(title="X")
    assert meta.imdb_id is None
    assert meta.budget is None
    assert meta.revenue is None
    assert meta.vote_average is None
    assert meta.vote_count is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (["Action", "Drama"], ["Action", "Drama"]),
        (("Action", "Drama"), ["Action", "Drama"]),
        (np.array(["Action", "Drama"]), ["Action", "Drama"]),
        ([1, 2], ["1", "2"]),
        ("['Action', 'Drama']", ["Action", "Drama"]),
        ('["Action", "Drama"]', ["Action", "Drama"]),
        ("  ['Action']  ", ["Action"]),
        ("[]", []),
    ],
)
def test_parse_list_valid(value, expected):
    assert parse_list(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        math.nan,
        42,
        3.5,
        {"a": 1},
        "",
        "Action",
        "['Action'",
        "{'a': 1}",
        "('Action', 'Drama')",
        "__import__('os')",
        "[" * 100_000,
    ],
)
def test_parse_list_unparseable_returns_none(value):
    assert parse_list(value) is None


def test_clean_tmdb_drops_duplicate_rows_then_duplicate_ids():
    raw = pd.DataFrame(
        [
            tmdb_row(id=1),
            tmdb_row(id=1),  # exact duplicate row
            tmdb_row(id=1, title="Heat (copy)"),  # same id, different row
            tmdb_row(id=2, title="Ronin"),
        ]
    )
    df, counts = clean_tmdb(raw)
    assert df["id"].tolist() == [1, 2]
    assert df.loc[0, "title"] == "Heat"  # first row for an id is kept
    assert counts["tmdb_duplicate_rows"] == 1
    assert counts["tmdb_duplicate_ids"] == 1


def test_clean_tmdb_year_from_release_date():
    raw = pd.DataFrame(
        [
            tmdb_row(id=1, release_date="1995-12-15"),
            tmdb_row(id=2, release_date=None),
            tmdb_row(id=3, release_date="not a date"),
        ]
    )
    df, counts = clean_tmdb(raw)
    assert df.loc[0, "year"] == 1995
    assert df["year"].isna().tolist() == [False, True, True]
    assert counts["tmdb_rows_without_year"] == 2


def test_clean_tmdb_zero_budget_and_revenue_become_missing():
    raw = pd.DataFrame([tmdb_row(id=1), tmdb_row(id=2, budget=0, revenue=0)])
    df, _ = clean_tmdb(raw)
    assert str(df["budget"].dtype) == "Int64"
    assert df.loc[0, "budget"] == 60_000_000
    assert df.loc[0, "revenue"] == 187_000_000
    assert pd.isna(df.loc[1, "budget"])
    assert pd.isna(df.loc[1, "revenue"])


def test_clean_tmdb_parses_list_columns_and_counts_malformed():
    raw = pd.DataFrame(
        [
            tmdb_row(id=1),
            tmdb_row(id=2, genres="['Action'", cast=None),
        ]
    )
    df, counts = clean_tmdb(raw)
    assert df.loc[0, "genres"] == ["Action", "Crime"]
    assert df.loc[0, "production_countries"] == ["United States of America"]
    assert df.loc[1, "genres"] == []
    assert df.loc[1, "cast"] == []
    assert counts["tmdb_malformed_list_cells"] == 2


def test_clean_tmdb_adds_title_key():
    df, _ = clean_tmdb(pd.DataFrame([tmdb_row(title="Se7en: Director's Cut")]))
    assert df.loc[0, "title_key"] == "se7en director s cut"


def test_clean_moviesum_splits_title_and_year_on_last_underscore():
    raw = pd.DataFrame(
        {
            "movie_name": ["Heat_1995", "Mad_Max_1979", "M*A*S*H_1970"],
            "imdb_id": ["tt0113277", "tt0079501", "tt0066026"],
            "script": ["s1", "s2", "s3"],
            "summary": ["a", "b", "c"],
            "split": ["train", "validation", "test"],
        }
    )
    df, counts = clean_moviesum(raw)
    assert df["title"].tolist() == ["Heat", "Mad_Max", "M*A*S*H"]
    assert df["year"].tolist() == [1995, 1979, 1970]
    assert df["title_key"].tolist() == ["heat", "mad max", "m a s h"]
    assert df["imdb_id"].tolist() == ["tt0113277", "tt0079501", "tt0066026"]
    assert df["split"].tolist() == ["train", "validation", "test"]
    assert counts["moviesum_bad_movie_name"] == 0


def test_clean_moviesum_skips_and_counts_bad_movie_names():
    raw = pd.DataFrame(
        {
            "movie_name": ["Heat_1995", "NoYear", "Heat_95", "_1995", None],
            "imdb_id": ["tt1", "tt2", "tt3", "tt4", "tt5"],
        }
    )
    df, counts = clean_moviesum(raw)
    assert df["imdb_id"].tolist() == ["tt1"]
    assert counts["moviesum_bad_movie_name"] == 4


def test_clean_tmdb_drops_and_counts_missing_or_empty_titles():
    raw = pd.DataFrame(
        [
            tmdb_row(id=1, title="Heat"),
            tmdb_row(id=2, title=None),
            tmdb_row(id=3, title="   "),
            tmdb_row(id=4, title="!!!"),
        ]
    )
    df, counts = clean_tmdb(raw)
    assert df["id"].tolist() == [1]
    assert counts["tmdb_rows_without_title"] == 3


def test_clean_moviesum_counts_titles_that_normalize_to_empty():
    raw = pd.DataFrame([moviesum_row("Heat_1995", "tt1"), moviesum_row("..._1999", "tt2")])
    df, counts = clean_moviesum(raw)
    assert df["imdb_id"].tolist() == ["tt1"]
    assert counts["moviesum_bad_movie_name"] == 1


def test_merge_exact_match_output_shape():
    out, report = run_merge(
        [moviesum_row("Heat_1995", "tt0113277", split="test")],
        [tmdb_row(id=949, title="Heat", release_date="1995-12-15")],
    )
    assert list(out.columns) == OUTPUT_COLUMNS
    assert not any(c.endswith(("_x", "_y")) for c in out.columns)
    row = out.iloc[0]
    assert row["imdb_id"] == "tt0113277"
    assert row["tmdb_id"] == 949
    assert row["year"] == 1995
    assert row["split"] == "test"
    assert row["match_method"] == "exact"
    assert row["genres"] == ["Action", "Crime"]
    assert row["script"] == "<script>Heat_1995</script>"
    assert report["exact"] == 1
    assert report["final_rows"] == 1


def test_merge_title_from_tmdb_year_from_moviesum():
    out, _ = run_merge(
        [moviesum_row("Se7en_1995", "tt0114369")],
        [tmdb_row(id=807, title="Se7en!", release_date="1996-01-01")],
    )
    assert out.loc[0, "title"] == "Se7en!"  # TMDB title
    assert out.loc[0, "year"] == 1995  # MovieSum year, not TMDB's 1996


def test_merge_year_pm1_fallback():
    out, report = run_merge(
        [moviesum_row("Heat_1995", "tt1"), moviesum_row("Ronin_1998", "tt2")],
        [
            tmdb_row(id=1, title="Heat", release_date="1996-02-01"),
            tmdb_row(id=2, title="Ronin", release_date="2000-09-25"),  # 2 years off
        ],
    )
    assert out["imdb_id"].tolist() == ["tt1"]
    assert out.loc[0, "match_method"] == "year_pm1"
    assert report["year_pm1"] == 1
    assert report["unmatched"] == 1


def test_merge_exact_candidate_beats_fallback_candidate():
    out, report = run_merge(
        [moviesum_row("Heat_1995", "tt1")],
        [
            tmdb_row(id=1, title="Heat", release_date="1994-06-01"),
            tmdb_row(id=2, title="Heat", release_date="1995-12-15"),
        ],
    )
    assert out.loc[0, "tmdb_id"] == 2
    assert out.loc[0, "match_method"] == "exact"
    assert report["ambiguous"] == 0


def test_merge_drops_and_counts_ambiguous_rows():
    out, report = run_merge(
        [moviesum_row("Emma_1996", "tt1"), moviesum_row("Alone_2021", "tt2")],
        [
            tmdb_row(id=1, title="Emma", release_date="1996-08-02"),
            tmdb_row(id=2, title="Emma", release_date="1996-10-02"),
            tmdb_row(id=3, title="Alone", release_date="2020-10-23"),
            tmdb_row(id=4, title="Alone", release_date="2022-09-10"),
        ],
    )
    assert out.empty
    assert list(out.columns) == OUTPUT_COLUMNS
    assert report["ambiguous"] == 2
    assert report["unmatched"] == 0


def test_merge_skips_tmdb_rows_without_year():
    out, report = run_merge(
        [moviesum_row("Heat_1995", "tt1")],
        [tmdb_row(id=1, title="Heat", release_date=None)],
    )
    assert out.empty
    assert report["unmatched"] == 1


def test_merge_dedupes_imdb_id_preferring_exact_then_row_order():
    out, report = run_merge(
        [
            moviesum_row("MASH_1970", "tt0066026"),  # matches via year_pm1
            moviesum_row("M*A*S*H_1970", "tt0066026", split="validation"),  # exact
            moviesum_row("Star Wars_1977", "tt0076759"),
            moviesum_row("Star Wars_1977", "tt0076759", split="test"),
        ],
        [
            tmdb_row(id=10, title="MASH", release_date="1971-01-01"),
            tmdb_row(id=11, title="M*A*S*H", release_date="1970-01-25"),
            tmdb_row(id=12, title="Star Wars", release_date="1977-05-25"),
        ],
    )
    assert out["imdb_id"].tolist() == ["tt0066026", "tt0076759"]
    assert out.loc[0, "tmdb_id"] == 11
    assert out.loc[0, "match_method"] == "exact"
    assert out.loc[1, "split"] == "train"  # first row kept on a tie
    assert out["imdb_id"].is_unique
    assert report["duplicate_imdb_rows_removed"] == 2
    assert report["final_rows"] == 2


def test_merge_empty_budget_stays_missing():
    out, _ = run_merge(
        [moviesum_row("Heat_1995", "tt1")],
        [tmdb_row(id=1, title="Heat", budget=0)],
    )
    assert pd.isna(out.loc[0, "budget"])


def test_merge_invalid_row_raises_with_imdb_id():
    with pytest.raises(ValueError, match="tt0113277"):
        run_merge(
            [moviesum_row("Heat_1995", "tt0113277")],
            [tmdb_row(id=1, title="Heat", vote_count="lots")],
        )


def test_main_missing_input_names_file_and_downloader(tmp_path, monkeypatch):
    monkeypatch.setattr(merge, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(merge, "PROCESSED_DIR", tmp_path / "processed")
    with pytest.raises(FileNotFoundError, match=r"moviesum_train\.parquet.*download_dataset\.py"):
        merge.main()


def test_main_writes_processed_parquet(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    for split, rows in {
        "train": [moviesum_row("Heat_1995", "tt1")],
        "validation": [moviesum_row("Ronin_1998", "tt2")],
        "test": [moviesum_row("Unknown Film_2001", "tt3")],
    }.items():
        frame = pd.DataFrame(rows).drop(columns="split")  # split comes from the file name
        frame.to_parquet(raw / f"moviesum_{split}.parquet")
    pd.DataFrame(
        [
            tmdb_row(id=1, title="Heat", release_date="1995-12-15", budget=0),
            tmdb_row(id=2, title="Ronin", release_date="1998-09-25"),
        ]
    ).to_parquet(raw / "tmdb_train.parquet")
    monkeypatch.setattr(merge, "RAW_DIR", raw)
    monkeypatch.setattr(merge, "PROCESSED_DIR", tmp_path / "processed")

    merge.main()

    written = pd.read_parquet(tmp_path / "processed" / "movies.parquet")
    assert list(written.columns) == OUTPUT_COLUMNS
    assert written["imdb_id"].tolist() == ["tt1", "tt2"]
    assert written["split"].tolist() == ["train", "validation"]
    assert pd.isna(written.loc[0, "budget"])
    assert list(written.loc[0, "genres"]) == ["Action", "Crime"]
    printed = capsys.readouterr().out
    assert "Wrote 2 films" in printed
    assert "unmatched: 1" in printed
