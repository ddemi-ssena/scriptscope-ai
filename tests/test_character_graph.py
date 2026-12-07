import pandas as pd
import pytest

from src.analysis import character_graph
from src.analysis.character_graph import (
    build_graph,
    draw_graph,
    graph_metrics,
    merge_voice_variants,
)
from src.schemas.character_graph import CharacterGraph
from src.schemas.screenplay import Scene

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def scene(index, **counts):
    names = {name.replace("_", " "): count for name, count in counts.items()}
    return Scene(index=index, heading=f"INT. ROOM {index}", characters=list(names), speech_counts=names)


def film():
    # ANNA-BOB share 2 scenes, ANNA-CARL 1; DAN talks alone in another component.
    return [
        scene(0, ANNA=2, BOB=1),
        scene(1),
        scene(2, ANNA=1, BOB=3, CARL=1),
        scene(3, DAN=1),
    ]


def analyze(scenes):
    return graph_metrics(build_graph(scenes), scenes, "tt1", "Film", {})


def test_voice_variants_merge_only_when_base_speaks():
    scenes = [
        Scene(index=0, heading="INT. A", characters=["WELLES", "WELLES' VOICE", "MARY'S VOICE"],
              speech_counts={"WELLES": 2, "WELLES' VOICE": 1, "MARY'S VOICE": 4}),
        Scene(index=1, heading="INT. B", characters=["WELLES VOICE", "DINO VELVET'S VOICE", "DINO VELVET"],
              speech_counts={"WELLES VOICE": 1, "DINO VELVET'S VOICE": 2, "DINO VELVET": 1}),
    ]
    merged_scenes, merged = merge_voice_variants(scenes)
    assert merged == {"DINO VELVET'S VOICE": "DINO VELVET", "WELLES VOICE": "WELLES", "WELLES' VOICE": "WELLES"}
    assert merged_scenes[0].speech_counts == {"WELLES": 3, "MARY'S VOICE": 4}
    assert merged_scenes[0].characters == ["WELLES", "MARY'S VOICE"]
    assert merged_scenes[1].speech_counts == {"WELLES": 1, "DINO VELVET": 3}
    assert merged_scenes[1].characters == ["WELLES", "DINO VELVET"]
    assert scenes[0].speech_counts["WELLES' VOICE"] == 1  # input left unchanged


def test_no_variants_returns_scenes_unchanged():
    scenes = film()
    assert merge_voice_variants(scenes) == (scenes, {})


def test_edges_weighted_by_shared_scenes():
    graph = build_graph(film())
    assert graph.edges["ANNA", "BOB"]["weight"] == 2
    assert graph.edges["ANNA", "CARL"]["weight"] == 1
    assert graph.edges["BOB", "CARL"]["weight"] == 1
    assert not graph.has_edge("ANNA", "DAN")


def test_node_attributes():
    graph = build_graph(film())
    assert graph.nodes["ANNA"] == {"speeches": 3, "scenes": 2, "first_scene": 0, "last_scene": 2}
    assert graph.nodes["DAN"] == {"speeches": 1, "scenes": 1, "first_scene": 3, "last_scene": 3}


def test_character_and_edge_metrics_are_sorted():
    result = analyze(film())
    assert [c.name for c in result.characters] == ["BOB", "ANNA", "CARL", "DAN"]
    bob = result.characters[0]
    assert (bob.speeches, bob.scenes, bob.degree, bob.weighted_degree) == (4, 2, 2, 3)
    assert bob.speech_share == pytest.approx(4 / 9)
    assert [(e.source, e.target, e.weight) for e in result.edges] == [
        ("ANNA", "BOB", 2), ("ANNA", "CARL", 1), ("BOB", "CARL", 1),
    ]


def test_film_metrics():
    metrics = analyze(film()).film
    assert metrics.character_count == 4
    assert metrics.edge_count == 3
    assert metrics.density == pytest.approx(3 / 6)
    assert metrics.total_speeches == 9
    assert metrics.scenes_with_dialogue == 3
    assert metrics.components == 2
    assert metrics.top_character == "BOB"
    assert metrics.top_speech_share == pytest.approx(4 / 9)


def test_top_character_tie_breaks_by_name():
    assert analyze([scene(0, ZOE=2, ADAM=2)]).film.top_character == "ADAM"


def test_single_character_has_zero_density():
    metrics = analyze([scene(0, ANNA=1)]).film
    assert (metrics.density, metrics.components, metrics.edge_count) == (0.0, 1, 0)


def test_film_without_speaking_characters():
    result = analyze([scene(0), scene(1)])
    assert result.characters == [] and result.edges == []
    metrics = result.film
    assert (metrics.character_count, metrics.total_speeches, metrics.components) == (0, 0, 0)
    assert metrics.top_character is None and metrics.density == 0.0 and metrics.top_speech_share == 0.0


@pytest.mark.parametrize("scenes", [film(), [scene(0)]])
def test_draw_graph_writes_png(tmp_path, scenes):
    path = tmp_path / "nested" / "graph.png"
    draw_graph(build_graph(scenes), "Film (tt1)", path)
    assert path.read_bytes().startswith(PNG_SIGNATURE)


def xml_script():
    return (
        "<script>"
        "<scene><stage_direction>INT. A - DAY</stage_direction>"
        "<character>ANNA</character><dialogue>Hi.</dialogue>"
        "<character>BOB</character><dialogue>Hey.</dialogue>"
        "<character>ANNA'S VOICE</character><dialogue>Echo.</dialogue></scene>"
        "<scene><stage_direction>EXT. B - NIGHT</stage_direction>"
        "<character>BOB (V.O.)</character><dialogue>Later.</dialogue></scene>"
        "</script>"
    )


@pytest.fixture
def film_data(tmp_path, monkeypatch):
    movies = tmp_path / "movies.parquet"
    pd.DataFrame({"imdb_id": ["tt1"], "title": ["Film One"], "script": [xml_script()]}).to_parquet(movies)
    monkeypatch.setattr(character_graph, "MOVIES_FILE", movies)
    monkeypatch.setattr(character_graph, "OUTPUT_DIR", tmp_path / "character_graph")
    return tmp_path / "character_graph"


def test_main_writes_json_and_png(film_data, capsys):
    character_graph.main(["tt1"])
    result = CharacterGraph.model_validate_json((film_data / "tt1.json").read_text(encoding="utf-8"))
    assert result.title == "Film One" and result.merged_names == {"ANNA'S VOICE": "ANNA"}
    assert [(c.name, c.speeches) for c in result.characters] == [("ANNA", 2), ("BOB", 2)]
    assert result.film.top_character == "ANNA"
    assert (film_data / "tt1.png").read_bytes().startswith(PNG_SIGNATURE)
    assert "2 characters, 1 pairs, top: ANNA (50% of speeches)" in capsys.readouterr().out


def test_main_unknown_film_raises(film_data):
    with pytest.raises(ValueError, match="No film with imdb_id 'tt404'"):
        character_graph.main(["tt404"])


def test_main_missing_dataset_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(character_graph, "MOVIES_FILE", tmp_path / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        character_graph.main(["tt1"])
