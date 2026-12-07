import pandas as pd
import pytest

from src.analysis import curves
from src.analysis.curves import VALENCE_SIGN, build_curves, draw_curves, read_analyses
from src.schemas.screenplay import Scene, SceneAnalysis

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def scenes():
    return [
        Scene(index=0, heading="", text="TITLE PAGE by someone"),
        Scene(index=1, heading="INT. A - DAY", text="One two three."),
        Scene(index=2, heading="EXT. B - NIGHT", text="Four five"),
        Scene(index=3, heading="INT. C - DAY", text=""),
    ]


def tag(index, emotion="fear", intensity=0.5, function="conflict"):
    return SceneAnalysis(scene_index=index, emotion=emotion, intensity=intensity,
                         narrative_function=function)


def write_tags(path, *analyses):
    path.write_text("".join(a.model_dump_json() + "\n" for a in analyses), encoding="utf-8")


def test_pacing_counts_words_and_drops_headless_scene():
    result = build_curves(scenes(), {})
    assert result.scene_indexes == [1, 2, 3]
    assert result.words == [3, 2, 0]


@pytest.mark.parametrize(
    "emotion, expected",
    [("joy", 0.5), ("anger", -0.5), ("fear", -0.5), ("sadness", -0.5),
     ("disgust", -0.5), ("surprise", 0.0), ("neutral", 0.0)],
)
def test_valence_per_emotion(emotion, expected):
    result = build_curves(scenes(), {1: tag(1, emotion, 0.5)})
    assert result.valences[0] == expected
    assert set(VALENCE_SIGN) == {"anger", "disgust", "fear", "joy", "sadness", "surprise", "neutral"}


def test_partial_tags_leave_none_gaps():
    result = build_curves(scenes(), {1: tag(1, "joy", 0.8), 3: tag(3, "sadness", 0.4)})
    assert result.emotions == ["joy", None, "sadness"]
    assert result.intensities == [0.8, None, 0.4]
    assert result.valences == [0.8, None, -0.4]
    assert result.tagged_count == 2


def test_no_headed_scene_raises():
    with pytest.raises(ValueError, match="no headed scenes"):
        build_curves([Scene(index=0, heading="", text="front matter")], {})


def test_missing_tag_file_means_nothing_tagged(tmp_path):
    assert read_analyses(tmp_path / "none.jsonl", {1, 2}) == {}


def test_read_analyses_round_trip(tmp_path):
    path = tmp_path / "tags.jsonl"
    write_tags(path, tag(1), tag(3, "joy", 0.9))
    assert read_analyses(path, {1, 2, 3}) == {1: tag(1), 3: tag(3, "joy", 0.9)}


@pytest.mark.parametrize(
    "lines, message",
    [
        ([tag(1).model_dump_json(), "{not json"], r"tags.jsonl:2: invalid SceneAnalysis"),
        ([tag(1).model_dump_json(), tag(1).model_dump_json()], r"tags.jsonl:2: duplicate scene_index 1"),
        ([tag(9).model_dump_json()], r"tags.jsonl:1: scene_index 9 is not a headed scene"),
    ],
)
def test_read_analyses_errors_name_the_line(tmp_path, lines, message):
    path = tmp_path / "tags.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_analyses(path, {1, 2})


def test_read_analyses_splits_on_newline_only(tmp_path):
    # A raw U+2028 inside a line must not split it (lesson from fix F-03).
    path = tmp_path / "tags.jsonl"
    line = tag(1).model_dump_json()[:-1] + ', "note": "a\u2028b"}'
    path.write_text(line + "\n", encoding="utf-8")
    assert read_analyses(path, {1}) == {1: tag(1)}


@pytest.mark.parametrize("tagged", [{}, {1: tag(1, "joy", 0.2)}, {1: tag(1), 2: tag(2), 3: tag(3)}])
def test_draw_curves_writes_png(tmp_path, tagged):
    path = tmp_path / "nested" / "film.png"
    draw_curves(build_curves(scenes(), tagged), "Film (tt1)", path)
    assert path.read_bytes().startswith(PNG_SIGNATURE)


def xml_script():
    return (
        "<script><scene><scene_description>FILM by someone</scene_description></scene>"
        "<scene><stage_direction>INT. A - DAY</stage_direction><dialogue>Hello there.</dialogue></scene>"
        "<scene><stage_direction>EXT. B - NIGHT</stage_direction><dialogue>Run.</dialogue></scene>"
        "</script>"
    )


@pytest.fixture
def film_data(tmp_path, monkeypatch):
    movies = tmp_path / "movies.parquet"
    pd.DataFrame({"imdb_id": ["tt1"], "title": ["Film One"], "script": [xml_script()]}).to_parquet(movies)
    tags_dir = tmp_path / "scene_analysis"
    tags_dir.mkdir()
    monkeypatch.setattr(curves, "MOVIES_FILE", movies)
    monkeypatch.setattr(curves, "TAGS_DIR", tags_dir)
    monkeypatch.setattr(curves, "CURVES_DIR", tmp_path / "curves")
    return tmp_path


def test_main_writes_png_and_reports_counts(film_data, capsys):
    write_tags(film_data / "scene_analysis" / "tt1.jsonl", tag(1, "joy", 0.7))
    curves.main(["tt1"])
    output = film_data / "curves" / "tt1.png"
    assert output.read_bytes().startswith(PNG_SIGNATURE)
    assert "tagged 1 of 2 scenes" in capsys.readouterr().out


def test_main_without_tags_still_draws_pacing(film_data, capsys):
    curves.main(["tt1"])
    assert (film_data / "curves" / "tt1.png").exists()
    assert "tagged 0 of 2 scenes" in capsys.readouterr().out


def test_main_unknown_film_raises(film_data):
    with pytest.raises(ValueError, match="No film with imdb_id 'tt404'"):
        curves.main(["tt404"])


def test_main_missing_dataset_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(curves, "MOVIES_FILE", tmp_path / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        curves.main(["tt1"])
