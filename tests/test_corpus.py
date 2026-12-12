import json
import re

import pandas as pd
import pytest

from src.analysis import corpus, scene_tagger
from src.analysis.corpus import draw_corpus_sample, spread_scenes
from src.schemas.corpus import CorpusSample
from src.schemas.screenplay import Scene, SceneAnalysis


def movies_frame(per_split=None):
    """Films with vote_average 1..n per split; train cuts land at its tertiles."""
    per_split = per_split or {"train": 30, "validation": 6, "test": 9}
    rows = []
    for split, count in per_split.items():
        for i in range(count):
            rows.append({"imdb_id": f"{split[:2]}{i:03d}", "title": f"{split} {i}", "split": split,
                         "vote_average": 1 + 9 * i / max(count - 1, 1)})
    return pd.DataFrame(rows)


def test_cuts_come_from_the_train_split_only():
    movies = movies_frame()
    shifted = movies.copy()
    shifted.loc[shifted["split"] != "train", "vote_average"] += 100
    a = draw_corpus_sample(movies, per_tier=3)
    b = draw_corpus_sample(shifted, per_tier=3)
    assert a.cuts == b.cuts == scene_tagger_cuts(movies)


def scene_tagger_cuts(movies):
    from src.reception.baseline import tier_cuts

    return tier_cuts(movies.loc[movies["split"] == "train", "vote_average"])


def test_each_tier_gets_per_tier_films_spread_over_splits_in_proportion():
    movies = movies_frame()
    sample = draw_corpus_sample(movies, per_tier=6)
    assert len(sample.films) == 18
    for tier in ("high", "medium", "low"):
        films = [film for film in sample.films if film.tier == tier]
        assert len(films) == 6
        splits = pd.Series([film.split for film in films]).value_counts().to_dict()
        assert sum(splits.values()) == 6
        assert splits.get("train", 0) >= splits.get("test", 0) >= splits.get("validation", 0)
    for film in sample.films:  # every film's stored tier matches its rating
        row = movies.set_index("imdb_id").loc[film.imdb_id]
        assert film.vote_average == row["vote_average"] and film.split == row["split"]


def test_allocation_uses_largest_remainder():
    assert corpus._allocate(5, {"train": 10, "validation": 3, "test": 2}) == {"train": 3, "validation": 1, "test": 1}
    assert corpus._allocate(50, {"train": 40, "validation": 5, "test": 5}) == {"train": 40, "validation": 5,
                                                                               "test": 5}


def test_same_seed_same_sample_and_order_is_independent_of_row_order():
    movies = movies_frame()
    a = draw_corpus_sample(movies, per_tier=4, seed=7)
    b = draw_corpus_sample(movies.sample(frac=1, random_state=3), per_tier=4, seed=7)
    c = draw_corpus_sample(movies, per_tier=4, seed=8)
    assert a == b
    assert a != c


def test_order_is_round_robin_by_tier():
    sample = draw_corpus_sample(movies_frame(), per_tier=4)
    assert [film.tier for film in sample.films] == ["high", "medium", "low"] * 4


def test_a_tier_with_too_few_films_fails_clearly():
    with pytest.raises(ValueError, match=r"Only \d+ films are in the \w+ tier; --per-tier 40"):
        draw_corpus_sample(movies_frame(), per_tier=40)


def scenes(n):
    return [Scene(index=i, heading=f"INT. ROOM {i} - DAY", text=f"Line {i}.") for i in range(n)]


def test_spread_scenes_keeps_first_and_last_and_returns_count():
    chosen = spread_scenes(scenes(100), 30)
    indexes = [scene.index for scene in chosen]
    assert len(indexes) == 30 == len(set(indexes))
    assert indexes[0] == 0 and indexes[-1] == 99 and indexes == sorted(indexes)
    assert [s.index for s in spread_scenes(scenes(31), 30)][-1] == 30


def test_spread_scenes_returns_every_scene_when_there_are_fewer():
    assert [s.index for s in spread_scenes(scenes(12), 30)] == list(range(12))
    assert [s.index for s in spread_scenes(scenes(30), 30)] == list(range(30))
    assert [s.index for s in spread_scenes(scenes(5), 1)] == [0]


def xml_script(n_scenes):
    lead = "<scene><scene_description>A SCRIPT by Someone</scene_description></scene>"
    body = "".join(f"<scene><stage_direction>INT. ROOM {i} - DAY</stage_direction>"
                   f"<dialogue>Line {i}.</dialogue></scene>" for i in range(n_scenes))
    return f"<script>{lead}{body}</script>"


@pytest.fixture
def corpus_data(tmp_path, monkeypatch):
    movies = movies_frame({"train": 9, "validation": 0, "test": 0})
    movies["script"] = [xml_script(5 + i) for i in range(len(movies))]
    path = tmp_path / "movies.parquet"
    movies.to_parquet(path)
    monkeypatch.setattr(scene_tagger, "MOVIES_FILE", path)
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", tmp_path / "scene_analysis")
    monkeypatch.setattr(corpus, "SAMPLE_FILE", tmp_path / "corpus" / "sample.json")
    monkeypatch.setattr(corpus, "SCENES_PER_FILM", 4)
    out = []
    corpus.main(["sample", "--per-tier", "2"], show=out.append)
    return tmp_path, out


def scene_indexes(prompt):
    return [int(i) for i in re.findall(r"^SCENE (\d+)$", prompt, flags=re.MULTILINE)]


def batch_answer():
    """A generate that answers every scene index found in a batch prompt."""
    calls = []

    def generate(prompt):
        calls.append(prompt)
        indexes = scene_indexes(prompt)
        return json.dumps({"scenes": [{"scene_index": i, "emotion": "joy", "intensity": 0.5,
                                       "narrative_function": "setup"} for i in indexes]})

    generate.calls = calls
    return generate


def tagged(tmp_path, imdb_id):
    path = tmp_path / "scene_analysis" / f"{imdb_id}.jsonl"
    if not path.exists():
        return []
    return [SceneAnalysis.model_validate_json(line).scene_index for line in path.read_text().splitlines()]


def sample_of(tmp_path):
    return CorpusSample.model_validate_json((tmp_path / "corpus" / "sample.json").read_text())


def test_sample_writes_the_file_and_refuses_a_second_draw(corpus_data):
    tmp_path, out = corpus_data
    sample = sample_of(tmp_path)
    assert len(sample.films) == 6 and sample.scenes_per_film == 4
    assert any("Tier cuts" in line for line in out)
    before = (tmp_path / "corpus" / "sample.json").read_bytes()
    with pytest.raises(FileExistsError, match="--overwrite"):
        corpus.main(["sample", "--per-tier", "2"], show=lambda line: None)
    assert (tmp_path / "corpus" / "sample.json").read_bytes() == before
    corpus.main(["sample", "--per-tier", "1", "--overwrite"], show=lambda line: None)
    assert len(sample_of(tmp_path).films) == 3


def test_fake_answer_reads_the_batch_prompt_markers():
    assert scene_indexes(scene_tagger.build_batch_prompt(scenes(3))) == [0, 1, 2]


def test_tag_sends_only_the_chosen_scenes(corpus_data):
    tmp_path, _ = corpus_data
    generate = batch_answer()
    corpus.main(["tag", "--films", "1", "--batch", "15"], generate=generate, show=lambda line: None)
    film = sample_of(tmp_path).films[0]
    plan = corpus.plan_films(sample_of(tmp_path))[0]
    assert len(generate.calls) == 1
    assert tagged(tmp_path, film.imdb_id) == [scene.index for scene in plan.chosen]
    assert len(plan.chosen) == 4 and plan.chosen[0].index == 1  # headed scenes start after the title page


def test_films_limit_and_resume_send_nothing_for_saved_scenes(corpus_data):
    tmp_path, _ = corpus_data
    films = sample_of(tmp_path).films
    corpus.main(["tag", "--films", "1"], generate=batch_answer(), show=lambda line: None)
    assert tagged(tmp_path, films[0].imdb_id) and not tagged(tmp_path, films[1].imdb_id)
    generate = batch_answer()
    corpus.main(["tag", "--films", "1"], generate=generate, show=lambda line: None)
    assert len(generate.calls) == 1
    assert len(tagged(tmp_path, films[0].imdb_id)) == 4 and len(tagged(tmp_path, films[1].imdb_id)) == 4


def test_a_fully_tagged_film_costs_no_request(corpus_data):
    tmp_path, _ = corpus_data
    corpus.main(["tag"], generate=batch_answer(), show=lambda line: None)
    generate = batch_answer()
    out = []
    corpus.main(["tag"], generate=generate, show=out.append)
    assert generate.calls == []
    assert "Films complete: 6 of 6" in out


def test_quota_stop_keeps_the_first_batch_and_exits_1(corpus_data):
    tmp_path, _ = corpus_data
    answer = batch_answer()

    def generate(prompt):
        if answer.calls:
            raise scene_tagger.GeminiStopped("Gemini's daily free-tier quota is used up. Progress is saved.")
        return answer(prompt)

    out = []
    with pytest.raises(SystemExit) as stopped:
        corpus.main(["tag", "--batch", "2"], generate=generate, show=out.append)
    assert stopped.value.code == 1
    film = sample_of(tmp_path).films[0]
    assert len(tagged(tmp_path, film.imdb_id)) == 2
    assert any("saved 2 scenes this run" in line for line in out)
    assert out[-1].startswith("Gemini's daily free-tier quota is used up")


def test_a_failed_scene_is_listed_and_retried_next_run(corpus_data):
    tmp_path, _ = corpus_data
    answer = batch_answer()

    def drop_last(prompt):
        data = json.loads(answer(prompt))
        data["scenes"] = data["scenes"][:-1]
        return json.dumps(data)

    out = []
    corpus.main(["tag", "--films", "1"], generate=drop_last, show=out.append)
    assert any("failed scene" in line and "retried next run" in line for line in out)
    film = sample_of(tmp_path).films[0]
    assert len(tagged(tmp_path, film.imdb_id)) == 3
    generate = batch_answer()
    corpus.main(["tag", "--films", "1"], generate=generate, show=lambda line: None)
    assert len(generate.calls) == 1 and len(scene_indexes(generate.calls[0])) == 1
    assert len(tagged(tmp_path, film.imdb_id)) == 4


def test_status_counts_complete_partial_and_not_started(corpus_data):
    tmp_path, _ = corpus_data
    films = sample_of(tmp_path).films
    corpus.main(["tag", "--films", "1"], generate=batch_answer(), show=lambda line: None)
    path = tmp_path / "scene_analysis" / f"{films[1].imdb_id}.jsonl"
    first = corpus.plan_films(sample_of(tmp_path))[1].chosen[0].index
    path.write_text(SceneAnalysis(scene_index=first, emotion="joy", intensity=0.5,
                                  narrative_function="setup").model_dump_json() + "\n")
    out = []
    corpus.main(["status"], show=out.append)
    assert "| high | 1 | 0 | 1 |" in out and "| medium | 0 | 1 | 1 |" in out
    assert "Films complete: 1 of 6" in out
    assert "Scenes tagged: 5 of 24 chosen" in out
    assert any(line.startswith("Requests left at --batch 15: 5 ") for line in out)


def test_missing_files_name_the_command_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "SAMPLE_FILE", tmp_path / "sample.json")
    with pytest.raises(FileNotFoundError, match="python -m src.analysis.corpus sample"):
        corpus.main(["status"])
    monkeypatch.setattr(scene_tagger, "MOVIES_FILE", tmp_path / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="python -m src.data_prep.merge"):
        corpus.main(["sample"])


@pytest.mark.parametrize("argv", [["tag", "--batch", "0"], ["tag", "--batch", "21"], ["tag", "--films", "0"],
                                  ["sample", "--per-tier", "0"]])
def test_bad_arguments_are_rejected(argv):
    with pytest.raises(SystemExit):
        corpus.main(argv)


def test_a_film_without_headed_scenes_is_skipped_and_reported(corpus_data, monkeypatch):
    tmp_path, _ = corpus_data
    movies = pd.read_parquet(scene_tagger.MOVIES_FILE)
    first = sample_of(tmp_path).films[0].imdb_id
    movies.loc[movies["imdb_id"] == first, "script"] = xml_script(0)
    movies.to_parquet(scene_tagger.MOVIES_FILE)
    out = []
    generate = batch_answer()
    corpus.main(["tag", "--films", "1"], generate=generate, show=out.append)
    assert any(first in line and "no headed scenes, skipped" in line for line in out)
    assert len(generate.calls) == 1 and not tagged(tmp_path, first)
    assert any("(1 skipped: no headed scenes)" in line for line in out)
