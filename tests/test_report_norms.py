import json

import pandas as pd
import pytest

from src.report import norms
from src.report.norms import (DIALOGUE_FEATURES, STRUCTURE_FEATURES, build_norms, compare, format_value,
                              percentile)
from tests.test_report_coverage import FULL, xml_script, xml_scene


def test_percentile_mid_rank():
    values = [1.0, 2.0, 2.0, 3.0]
    assert percentile(values, 0.5) == 0.0
    assert percentile(values, 9.0) == 100.0
    assert percentile(values, 2.0) == 50.0  # one below, two equal: (1 + 1) / 4
    assert percentile(values, 2.5) == 75.0


def fake_norms():
    spread = [float(v) for v in range(100)]  # value v sits at percentile v + 0.5
    return {"films": 100, "features": {name: spread for name in STRUCTURE_FEATURES + DIALOGUE_FEATURES}}


def test_labels_follow_the_thresholds():
    features = {name: 50.0 for name in STRUCTURE_FEATURES + DIALOGUE_FEATURES}
    features.update(scene_count=10.0, median_scene_words=19.0, short_scene_share=20.0, long_scene_share=90.0)
    result = {c.feature: c for c in compare(features, fake_norms(), STRUCTURE_FEATURES)}
    assert (result["scene_count"].label, result["scene_count"].percentile) == ("low", 10.5)
    assert result["median_scene_words"].label == "low"  # 19.5
    assert result["short_scene_share"].label == "typical"  # 20.5
    assert result["long_scene_share"].label == "high"
    assert result["int_share"].label == "typical"
    assert (result["int_share"].p25, result["int_share"].p75) == (24.75, 74.25)


def test_file_input_compares_structure_only():
    features = {name: 1.0 for name in STRUCTURE_FEATURES + DIALOGUE_FEATURES}
    assert [c.feature for c in compare(features, fake_norms(), STRUCTURE_FEATURES)] == list(STRUCTURE_FEATURES)
    assert len(STRUCTURE_FEATURES) == 6 and len(DIALOGUE_FEATURES) == 5


def test_format_value():
    assert format_value("short_scene_share", 0.444) == "44%"
    assert format_value("graph_density", 0.1312) == "0.13"
    assert format_value("speeches_per_scene", 2.94) == "2.9"
    assert format_value("scene_count", 1282.0) == "1,282"


def movies():
    return pd.DataFrame([
        {"script": FULL, "vote_average": 8.0},
        {"script": xml_script(xml_scene("INT. A - DAY", "ANNA", words=5)), "vote_average": 7.3},
        {"script": "<script><scene><scene_description>no heading</scene_description></scene></script>",
         "vote_average": 7.5},
        {"script": FULL, "vote_average": 6.0},
    ])


def test_build_norms_uses_the_cut_and_counts_skips():
    result = build_norms(movies(), 7.3)
    assert (result["films"], result["skipped"], result["vote_average_cut"]) == (2, 1, 7.3)
    assert result["features"]["scene_count"] == [1.0, 3.0]
    assert set(result["features"]) == set(STRUCTURE_FEATURES + DIALOGUE_FEATURES)


def test_build_norms_without_any_film_raises():
    with pytest.raises(ValueError, match="No film at or above"):
        build_norms(movies(), 9.0)


@pytest.fixture
def files(tmp_path, monkeypatch):
    movies_file = tmp_path / "movies.parquet"
    movies().to_parquet(movies_file)
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"cuts": [6.5, 7.3]}), encoding="utf-8")
    monkeypatch.setattr(norms, "MOVIES_FILE", movies_file)
    monkeypatch.setattr(norms, "RECEPTION_META", meta)
    monkeypatch.setattr(norms, "NORMS_FILE", tmp_path / "reports" / "norms.json")
    return tmp_path


def test_cli_build_writes_and_loads(files, capsys):
    assert norms.load_norms() is None
    norms.main(["build"])
    assert "2 films with vote_average >= 7.300, skipped 1" in capsys.readouterr().out
    assert norms.load_norms()["features"]["scene_count"] == [1.0, 3.0]


def test_cli_missing_inputs(files, monkeypatch):
    monkeypatch.setattr(norms, "MOVIES_FILE", files / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        norms.main(["build"])
    monkeypatch.setattr(norms, "RECEPTION_META", files / "missing.json")
    with pytest.raises(FileNotFoundError, match="src.reception.baseline train"):
        norms.main(["build"])
