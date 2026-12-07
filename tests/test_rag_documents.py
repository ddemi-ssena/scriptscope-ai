import numpy as np
import pandas as pd
import pytest

from src.rag.documents import film_documents, structural_note
from src.schemas.screenplay import Scene


def scene(index, heading, words, **counts):
    return Scene(index=index, heading=heading, text=" ".join(["w"] * words),
                 characters=list(counts), speech_counts=counts)


def test_structural_note_sentences():
    note = structural_note([
        Scene(index=0, heading="", text="TITLE PAGE"),
        scene(1, "INT. A - DAY", 10, ANNA=3, BOB=1),
        scene(2, "EXT. B - NIGHT", 600),
        scene(3, "INT. C - NIGHT", 40, ANNA=1, CARL=3),
    ])
    assert note == (
        "3 scenes and about 650 words; a typical scene runs 40 words. "
        "67% of scenes are short (under 50 words) and 33% are long (over 500 words). "
        "67% of scenes are interiors and 67% take place at night. "
        "Dialogue appears in 67% of scenes, about 2.7 speeches per scene. "
        "3 speaking characters; most speeches go to ANNA (50%), CARL (38%), BOB (12%). "
        "The character network has density 0.67."
    )


def test_structural_note_without_dialogue():
    note = structural_note([scene(1, "EXT. A", 5)])
    assert note.endswith("No speaking characters were found.")
    assert "about 0.0 speeches per scene" in note


def test_structural_note_without_headed_scenes_raises():
    with pytest.raises(ValueError):
        structural_note([Scene(index=0, heading="", text="front matter")])


def xml_script(*speakers):
    lines = "".join(f"<character>{name}</character><dialogue>Line.</dialogue>" for name in speakers)
    return f"<script><scene><stage_direction>INT. A - DAY</stage_direction>{lines}</scene></script>"


def movies(**overrides):
    rows = [
        {"imdb_id": "tt1", "title": "Hit", "year": 2001, "genres": np.array(["Drama", "Crime"]),
         "summary": "A detective hunts a killer.", "script": xml_script("ANNA", "BOB"), "vote_average": 8.1},
        {"imdb_id": "tt2", "title": "Edge", "year": pd.NA, "genres": np.array([], dtype=object),
         "summary": "Two friends drift apart.", "script": xml_script("CARL"), "vote_average": 7.3},
        {"imdb_id": "tt3", "title": "Miss", "year": 1999, "genres": np.array(["Comedy"]),
         "summary": "A heist goes wrong.", "script": xml_script("DAN"), "vote_average": 7.29},
    ]
    frame = pd.DataFrame(rows)
    frame["year"] = frame["year"].astype("Int64")
    for column, value in overrides.items():
        frame[column] = value
    return frame


def test_only_films_at_or_above_the_cut_are_indexed():
    documents, counts = film_documents(movies(), high_cut=7.3)
    assert [d.id for d in documents] == ["tt1:summary", "tt1:structure", "tt2:summary", "tt2:structure"]
    assert counts == {"films": 2, "no_summary": 0, "no_structure": 0, "documents": 4}


def test_metadata_is_scalar_with_joined_genres_and_zero_for_missing_year():
    documents, _ = film_documents(movies(), high_cut=7.3)
    assert documents[0].metadata == {"imdb_id": "tt1", "title": "Hit", "year": 2001, "vote_average": 8.1,
                                     "kind": "summary", "genres": "Drama, Crime"}
    assert documents[1].metadata["kind"] == "structure"
    assert documents[2].metadata["year"] == 0 and documents[2].metadata["genres"] == ""
    assert documents[0].text == "A detective hunts a killer."
    assert documents[1].text.startswith("1 scenes and about 4 words")  # cue names + dialogue


def test_unparseable_script_keeps_summary_and_is_counted():
    frame = movies()
    frame.loc[0, "script"] = "not xml"
    documents, counts = film_documents(frame, high_cut=7.3)
    assert "tt1:structure" not in [d.id for d in documents] and "tt1:summary" in [d.id for d in documents]
    assert counts["no_structure"] == 1


def test_empty_summary_keeps_structure_and_is_counted():
    frame = movies()
    frame.loc[1, "summary"] = "  "
    documents, counts = film_documents(frame, high_cut=7.3)
    assert "tt2:summary" not in [d.id for d in documents] and "tt2:structure" in [d.id for d in documents]
    assert counts["no_summary"] == 1 and counts["documents"] == 3
