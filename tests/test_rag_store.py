import hashlib
import json

import numpy as np
import pandas as pd
import pytest
from chromadb.api.types import EmbeddingFunction

from src.analysis import scene_tagger
from src.analysis.arc import film_arc
from src.rag import store
from src.rag.documents import RagDocument
from src.rag.store import build_store, open_store, search, similar_to_film, similar_to_scenes
from src.schemas.screenplay import Scene, SceneAnalysis

DIMENSIONS = 64


class HashEmbedding(EmbeddingFunction):
    """Offline, deterministic bag-of-words vectors: no model download in tests."""

    def __init__(self) -> None:
        pass

    def __call__(self, input):
        vectors = []
        for text in input:
            vector = np.zeros(DIMENSIONS, dtype=np.float32)
            for word in text.lower().split():
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
            vector[0] += 0.01  # never all zeros
            vectors.append(vector)
        return vectors

    @staticmethod
    def name() -> str:
        return "test-hash"

    def get_config(self):
        return {}

    @staticmethod
    def build_from_config(config):
        return HashEmbedding()


def doc(imdb_id, kind, text, rating=8.0):
    return RagDocument(f"{imdb_id}:{kind}", text, {"imdb_id": imdb_id, "title": f"Film {imdb_id}", "year": 2000,
                                                   "vote_average": rating, "kind": kind, "genres": "Drama"})


DOCUMENTS = [
    doc("tt1", "summary", "a detective hunts a serial killer in the rain"),
    doc("tt1", "structure", "120 scenes mostly night interiors heavy dialogue"),
    doc("tt2", "summary", "two sisters run a bakery and fall in love"),
    doc("tt2", "structure", "80 scenes daylight exteriors light dialogue"),
    doc("tt3", "summary", "a killer stalks a small town detective"),
    doc("tt3", "structure", "100 scenes night exteriors chase sequences"),
]


@pytest.fixture(autouse=True)
def tags_dir(tmp_path, monkeypatch):
    """Never read the real data/processed/scene_analysis folder."""
    folder = tmp_path / "scene_analysis"
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", folder)
    return folder


@pytest.fixture
def collection(tmp_path):
    build_store(DOCUMENTS, tmp_path / "chroma", HashEmbedding())
    return open_store(tmp_path / "chroma", HashEmbedding())


def test_rebuild_does_not_duplicate(tmp_path):
    path = tmp_path / "chroma"
    build_store(DOCUMENTS, path, HashEmbedding())
    build_store(DOCUMENTS, path, HashEmbedding())
    assert open_store(path, HashEmbedding()).count() == len(DOCUMENTS)


def test_search_returns_distinct_films_best_first(collection):
    results = search(collection, "detective hunts killer", k=2)
    assert len(results) == 2
    assert {r.imdb_id for r in results} == {"tt1", "tt3"}
    assert results[0].distance <= results[1].distance
    assert results[0].matched_on == "summary"
    assert results[0].excerpt.startswith("a ") and len(results[0].excerpt) <= 200


def test_search_caps_at_available_films(collection):
    assert len(search(collection, "anything", k=10)) == 3


def test_kind_filter(collection):
    results = search(collection, "night interiors dialogue", k=3, kind="structure")
    assert results and all(r.matched_on == "structure" for r in results)


def test_similar_to_film_excludes_itself(collection):
    scenes = [Scene(index=1, heading="INT. A - NIGHT", text="w " * 30, characters=["ANNA"],
                    speech_counts={"ANNA": 1})]
    results = similar_to_film(collection, "tt1", "a detective hunts a serial killer in the rain", scenes, k=5)
    assert "tt1" not in [r.imdb_id for r in results]
    assert results[0].imdb_id == "tt3"


def test_similar_to_film_alternates_summary_and_structure(collection):
    scenes = [Scene(index=1, heading="INT. A - NIGHT", text="w " * 30)]
    results = similar_to_film(collection, "tt9", "two sisters run a bakery", scenes, k=3)
    assert [r.matched_on for r in results][:2] == ["summary", "structure"]
    assert results[0].imdb_id == "tt2"
    assert len({r.imdb_id for r in results}) == len(results) == 3


def test_similar_to_film_needs_summary_or_scenes(collection):
    with pytest.raises(ValueError, match="neither a summary nor headed scenes"):
        similar_to_film(collection, "tt9", " ", [], k=3)


def test_similar_to_scenes_matches_structure_documents(collection):
    scenes = [Scene(index=1, heading="EXT. ROAD - NIGHT", text="w " * 20)]
    results = similar_to_scenes(collection, scenes, k=2)
    assert len(results) == 2 and all(r.matched_on == "structure" for r in results)


def test_missing_store_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="build` first"):
        open_store(tmp_path / "nothing", HashEmbedding())


def test_empty_store_raises(tmp_path):
    build_store([], tmp_path / "chroma", HashEmbedding())
    with pytest.raises(ValueError, match="empty"):
        open_store(tmp_path / "chroma", HashEmbedding())


def xml_script(*speakers):
    lines = "".join(f"<character>{name}</character><dialogue>Line.</dialogue>" for name in speakers)
    return f"<script><scene><stage_direction>INT. A - DAY</stage_direction>{lines}</scene></script>"


@pytest.fixture
def film_data(tmp_path, monkeypatch):
    rows = [
        {"imdb_id": "tt1", "title": "Hunt", "year": 2001, "genres": np.array(["Crime"]),
         "summary": "a detective hunts a killer", "script": xml_script("ANNA", "BOB"), "vote_average": 8.0},
        {"imdb_id": "tt2", "title": "Bake", "year": 2005, "genres": np.array(["Romance"]),
         "summary": "sisters run a bakery", "script": xml_script("CARL"), "vote_average": 7.5},
        {"imdb_id": "tt3", "title": "Stalk", "year": 2010, "genres": np.array(["Thriller"]),
         "summary": "a killer stalks a detective", "script": xml_script("DAN"), "vote_average": 7.9},
        {"imdb_id": "tt4", "title": "Meh", "year": 2012, "genres": np.array(["Drama"]),
         "summary": "a detective retires", "script": xml_script("EVE"), "vote_average": 6.0},
    ]
    frame = pd.DataFrame(rows)
    frame["year"] = frame["year"].astype("Int64")
    movies = tmp_path / "movies.parquet"
    frame.to_parquet(movies)
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"cuts": [6.5, 7.3]}), encoding="utf-8")
    monkeypatch.setattr(store, "MOVIES_FILE", movies)
    monkeypatch.setattr(store, "RECEPTION_META", meta)
    monkeypatch.setattr(store, "STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(store, "EMBEDDING_FUNCTION", HashEmbedding())
    return tmp_path


def test_cli_build_search_and_similar(film_data, capsys):
    store.main(["build"])
    out = capsys.readouterr().out
    assert "Indexed 6 documents for 3 films (vote_average >= 7.300)" in out
    assert "with arc note: 0" in out
    store.main(["search", "detective killer", "--k", "2"])
    out = capsys.readouterr().out
    assert out.count("\n") == 2 and "Meh" not in out  # tt4 is below the cut
    store.main(["similar", "tt4"])  # a non-indexed film can still be the query
    out = capsys.readouterr().out
    assert out.startswith("References for Meh (tt4):") and "1. " in out
    store.main(["similar", "tt1", "--k", "5"])
    assert "Hunt" not in capsys.readouterr().out.split("\n", 1)[1]


def test_cli_unknown_film_raises(film_data):
    store.main(["build"])
    with pytest.raises(ValueError, match="No film with imdb_id 'tt404'"):
        store.main(["similar", "tt404"])


def test_cli_missing_reception_meta_raises(film_data, monkeypatch):
    monkeypatch.setattr(store, "RECEPTION_META", film_data / "missing.json")
    with pytest.raises(FileNotFoundError, match="src.reception.baseline train"):
        store.main(["build"])


def test_cli_missing_dataset_raises(film_data, monkeypatch):
    monkeypatch.setattr(store, "MOVIES_FILE", film_data / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        store.main(["build"])


ARC_DOCUMENTS = DOCUMENTS + [
    doc("tt1", "arc", "Emotional arc: a dark beginning, a dark middle and a dark end; it ends darker"),
    doc("tt2", "arc", "Emotional arc: a bright beginning, a bright middle and a bright end; it ends brighter"),
]


def tagged_scenes(folder, imdb_id, emotion, n=25):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [SceneAnalysis(scene_index=i, emotion=emotion, intensity=0.8, narrative_function="setup")
             .model_dump_json() for i in range(n)]
    (folder / f"{imdb_id}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [Scene(index=i, heading=f"INT. ROOM {i} - DAY", text="w " * 30) for i in range(n)]


@pytest.fixture
def arc_collection(tmp_path):
    build_store(ARC_DOCUMENTS, tmp_path / "chroma-arc", HashEmbedding())
    return open_store(tmp_path / "chroma-arc", HashEmbedding())


def test_tagged_film_alternates_summary_structure_and_arc(arc_collection, tags_dir):
    scenes = tagged_scenes(tags_dir, "tt9", "joy")
    results = similar_to_film(arc_collection, "tt9", "a detective hunts a serial killer in the rain", scenes, k=3)
    # summary -> tt1; structure's best is also tt1, so it is skipped; arc -> tt2 (the bright arc)
    assert [(r.matched_on, r.imdb_id) for r in results][:2] == [("summary", "tt1"), ("arc", "tt2")]
    arc_only = similar_to_film(arc_collection, "tt9", "", scenes, k=4)
    assert "arc" in [r.matched_on for r in arc_only]


def test_tagged_film_never_matches_itself_on_arc(arc_collection, tags_dir):
    scenes = tagged_scenes(tags_dir, "tt2", "joy")
    results = similar_to_film(arc_collection, "tt2", "two sisters run a bakery", scenes, k=3)
    assert "tt2" not in [r.imdb_id for r in results]


def test_untagged_film_queries_as_before(arc_collection, collection):
    scenes = [Scene(index=1, heading="INT. A - NIGHT", text="w " * 30)]
    with_arcs = similar_to_film(arc_collection, "tt9", "two sisters run a bakery", scenes, k=3)
    without = similar_to_film(collection, "tt9", "two sisters run a bakery", scenes, k=3)
    assert [(r.imdb_id, r.matched_on) for r in with_arcs] == [(r.imdb_id, r.matched_on) for r in without]
    assert "arc" not in [r.matched_on for r in with_arcs]


def test_similar_to_scenes_never_returns_arc_matches(arc_collection, tags_dir):
    scenes = tagged_scenes(tags_dir, "tt9", "joy")
    assert all(r.matched_on == "structure" for r in similar_to_scenes(arc_collection, scenes, k=3))


def test_search_by_arc_kind(arc_collection):
    results = search(arc_collection, "a bright end it ends brighter", k=1, kind="arc")
    assert [(r.imdb_id, r.matched_on) for r in results] == [("tt2", "arc")]


def test_similar_to_scenes_alternates_structure_and_arc_with_an_arc(arc_collection, tags_dir):
    scenes = tagged_scenes(tags_dir, "tt9", "joy")
    _, arc = film_arc("tt9", scenes)
    structure_only = similar_to_scenes(arc_collection, scenes, k=3)
    results = similar_to_scenes(arc_collection, scenes, k=3, arc=arc)
    assert results[0] == structure_only[0]
    assert ("arc", "tt2") in [(r.matched_on, r.imdb_id) for r in results]
    assert len({r.imdb_id for r in results}) == len(results) == 3


def test_similar_to_scenes_without_an_arc_is_structure_only(arc_collection, tags_dir):
    scenes = tagged_scenes(tags_dir, "tt9", "joy")
    assert similar_to_scenes(arc_collection, scenes, k=3, arc=None) == similar_to_scenes(arc_collection, scenes, k=3)
