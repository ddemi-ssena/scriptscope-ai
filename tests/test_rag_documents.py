import numpy as np
import pandas as pd
import pytest

from src.analysis import scene_tagger
from src.rag.documents import arc_note, film_documents, structural_note
from src.schemas.screenplay import Scene, SceneAnalysis


@pytest.fixture(autouse=True)
def tags_dir(tmp_path, monkeypatch):
    """Never read the real data/processed/scene_analysis folder."""
    folder = tmp_path / "scene_analysis"
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", folder)
    return folder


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
    assert counts == {"films": 2, "no_summary": 0, "no_structure": 0, "arc": 0, "documents": 4}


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


ARC = {"valence_beginning": -0.33, "valence_middle": -0.59, "valence_end": -0.48, "ending_shift": 0.11,
       "turning_points": 0.0, "emotion_diversity": 0.84, "setup_share": 0.17, "conflict_share": 0.17,
       "revelation_share": 0.10, "decision_share": 0.0, "action_share": 0.20, "transition_share": 0.30,
       "resolution_share": 0.06}


def test_arc_note_example():
    assert arc_note(ARC) == (
        "Emotional arc: a dark beginning (-0.33), a dark middle (-0.59) and a dark end (-0.48); it ends brighter "
        "than its middle. 0 turning points. Varied emotions (0.84). Most scenes are transition (30%), "
        "action (20%) and setup (17%)."
    )


@pytest.mark.parametrize("valence, word", [(-0.31, "dark"), (-0.3, "somewhat dark"), (-0.1, "neutral"),
                                           (0.1, "neutral"), (0.11, "somewhat bright"), (0.3, "somewhat bright"),
                                           (0.31, "bright")])
def test_arc_note_tone_edges(valence, word):
    assert f"a {word} beginning ({valence:+.2f})" in arc_note(ARC | {"valence_beginning": valence})


@pytest.mark.parametrize("shift, words", [(0.11, "ends brighter"), (0.1, "ends close"), (-0.1, "ends close"),
                                          (-0.11, "ends darker")])
def test_arc_note_ending_edges(shift, words):
    assert f"it {words}" in arc_note(ARC | {"ending_shift": shift})


@pytest.mark.parametrize("diversity, word", [(0.49, "Narrow"), (0.5, "Mixed"), (0.75, "Mixed"), (0.76, "Varied")])
def test_arc_note_variety_edges(diversity, word):
    assert f"{word} emotions ({diversity:.2f})." in arc_note(ARC | {"emotion_diversity": diversity})


def test_arc_note_lists_only_functions_that_occur():
    only_setup = {name: 0.0 for name in ARC if name.endswith("_share")} | {"setup_share": 1.0}
    assert arc_note(ARC | only_setup).endswith("Most scenes are setup (100%).")


def long_script(n=25):
    body = "".join(f"<scene><stage_direction>INT. ROOM {i} - DAY</stage_direction>"
                   f"<character>ANNA</character><dialogue>Line.</dialogue></scene>" for i in range(n))
    return f"<script>{body}</script>"


def write_tags(folder, imdb_id, indexes):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [SceneAnalysis(scene_index=i, emotion="joy", intensity=0.5, narrative_function="setup")
             .model_dump_json() for i in indexes]
    (folder / f"{imdb_id}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_tagged_film_gets_an_arc_document(tags_dir):
    frame = movies(script=long_script())
    write_tags(tags_dir, "tt1", range(25))  # an arc
    write_tags(tags_dir, "tt2", range(5))  # too few tags: no arc
    documents, counts = film_documents(frame, high_cut=7.3)
    assert [d.id for d in documents] == ["tt1:summary", "tt1:structure", "tt1:arc", "tt2:summary", "tt2:structure"]
    arc = documents[2]
    assert arc.metadata["kind"] == "arc" and arc.metadata["imdb_id"] == "tt1"
    assert arc.text.startswith("Emotional arc: a bright beginning (+0.50)")
    assert counts["arc"] == 1 and counts["documents"] == 5
